#include <filesystem>
#include "Algorithms/ElementSteering.h"

#include "AbsBeamline/ElementBase.h"
#include "Algorithms/CatalystScene.h"
#include "Stream/Registry/VisRegistryRuntime.h"
#include "Utilities/OpalException.h"

#include <algorithm>
#include <charconv>
#include <cmath>
#include <format>
#include <limits>
#include <string_view>

namespace {
    using Path = opalx::ElementSteering::Path;

    std::string formatPath(const Path& path) {
        std::string result;
        for (const auto& [name, index] : path) {
            if (!result.empty()) result += "::";
            result += std::format("{}[{}]", name, index);
        }
        return result;
    }

    struct Selector {
        Path parts;
        std::string attribute;
        bool shortName;
    };

    Selector parse(const std::string& text) {
        const auto arrow = text.find("->");
        if (arrow == text.npos)
            throw OpalException("CATALYST", "Expected occurrence->attribute in " + text);
        auto path = std::string_view(text).substr(0, arrow);
        Selector result{{}, text.substr(arrow + 2), path.find_first_of(":[") == path.npos};
        for (;;) {
            const auto sep     = path.find("::");
            const auto part    = path.substr(0, sep);
            const auto bracket = part.find('[');
            const auto name    = part.substr(0, bracket);
            if (name.empty() || name.find_first_of(":]* \t\n") != name.npos)
                throw OpalException("CATALYST", "Invalid occurrence name in " + text);
            int index = 0;  // An omitted index or [*] matches all siblings of this name.
            if (bracket != part.npos && part.substr(bracket) != "[*]") {
                if (part.back() != ']') throw OpalException("CATALYST", "Invalid index in " + text);
                const char* end = part.data() + part.size() - 1;
                auto parsed     = std::from_chars(part.data() + bracket + 1, end, index);
                if (parsed.ec != std::errc{} || parsed.ptr != end || index < 1)
                    throw OpalException("CATALYST", "Expected a positive index in " + text);
            }
            result.parts.emplace_back(name, index);
            if (sep == path.npos) return result;
            path.remove_prefix(sep + 2);
        }
    }

    bool matches(const Selector& selector, const Path& path) {
        if (selector.shortName) return path.back().first == selector.parts.front().first;
        return std::ranges::equal(selector.parts, path, [](const auto& filter, const auto& actual) {
            return filter.first == actual.first
                   && (!filter.second || filter.second == actual.second);
        });
    }
}  // namespace

void opalx::ElementSteering::enter(const std::string& name, int index, bool leaf) {
    path_m.emplace_back(name, index);
    if (leaf) occurrences_m.emplace(path_m, nullptr);
}

void opalx::ElementSteering::bindElement(std::shared_ptr<ElementBase> element) {
    auto& slot = occurrences_m.at(path_m);
    if (slot) throw OpalException("CATALYST", "Duplicate element occurrence " + formatPath(path_m));
    slot = std::move(element);
}

ippl::ProxyWriter::ScalarControls opalx::ElementSteering::configure(
        const std::vector<std::string>& selectors, ippl::VisRegistryRuntime& registry) {
    std::map<std::string, std::string> owners;
    ippl::ProxyWriter::ScalarControls labels;
    std::string error, manifest, conversions;
    std::vector<Control> controls;
    controls.reserve(selectors.size());
    try {
        if (!controls_m.empty())
            throw OpalException(
                    "CATALYST", "Steering controls are already registered for this track.");
        for (const auto& text : selectors) {
            const auto selector = parse(text);
            const bool rf       = selector.attribute == "LAG" || selector.attribute == "VOLT";
            auto& control       = controls.emplace_back();
            control.selector    = text;
            std::string members;
            for (const auto& [path, element] : occurrences_m) {
                if (!matches(selector, path)) continue;
                const auto target = formatPath(path) + "->" + selector.attribute;
                if (!element)
                    throw OpalException("CATALYST", "Unsupported steering target " + target);
                auto [owner, inserted] = owners.emplace(target, text);
                if (!inserted)
                    throw OpalException(
                            "CATALYST", "Overlapping STEER selectors " + owner->second + " and "
                                                + text + " both write " + target);
                auto parameter = bindSteeringParameter(
                        *element, selector.attribute, target, momentumScale_m);
                const double value = parameter.initial;
                if (!parameter.accepts(value))
                    throw OpalException("CATALYST", "Invalid initial steering value for " + target);
                conversions += std::format(
                        "{} {} {}\n", target, parameter.fieldFactor, parameter.fieldError);
                control.targets.push_back({target, std::move(parameter), value});
                members += std::format(" {}={}", target, value);
            }
            if (control.targets.empty())
                throw OpalException("CATALYST", "No occurrence matches " + text);
            if (selector.shortName && control.targets.size() > 1)
                throw OpalException(
                        "CATALYST",
                        "Ambiguous " + text + ". Select a qualified occurrence:" + members);
            control.proposed = control.targets.front().applied;
            control.mixed    = std::ranges::any_of(control.targets, [&](const auto& target) {
                return target.applied != control.proposed;
            });
            control.key      = (rf ? "RF" : "Magnet") + std::to_string(controls.size());
            const auto& key  = control.key;
            labels[key]      = {
                    text + " (" + control.targets.front().parameter.unit + ")",
                    "Initial element settings:" + members};
            if (control.mixed) {
                labels[key + "Apply"] = {
                        "Confirm " + text + " (initially mixed)",
                        "Select to set the first common value for " + text
                                + ". Initial settings:" + members};
            }
            manifest +=
                    text + " (" + control.targets.front().parameter.unit + "):" + members + "\n";
        }
    } catch (const OpalException& e) {
        error = e.what();
    }
    checkCatalystSetup(error);
    const auto comm         = ippl::Comm->getCommunicator();
    const auto rankSettings = manifest + conversions;
    int length              = rankSettings.size();
    MPI_Bcast(&length, 1, MPI_INT, 0, comm);
    std::string rootManifest = rankSettings;
    rootManifest.resize(length);
    MPI_Bcast(rootManifest.data(), length, MPI_CHAR, 0, comm);
    checkCatalystSetup(
            rootManifest == rankSettings ? ""
                                         : "Element steering targets, conversions or initial "
                                           "values differ across ranks.");
    controls_m = std::move(controls);
    for (auto& control : controls_m) {
        const auto& key = control.key;
        registry.add(key, control.proposed);
        if (control.mixed) registry.add(key + "Apply", control.confirm);
    }
    *ippl::Info << "Element steering controls:\n" << manifest << endl;
    return labels;
}

void opalx::ElementSteering::openBrowserJournal(const std::string& session) {
    std::string error;
    if (ippl::Comm->rank() == 0) {
        journal_m.open(std::filesystem::path(session) / "steering.csv");
        if (!journal_m) error = "Cannot open browser steering journal in " + session;
    }
    checkCatalystSetup(error);
}

void opalx::ElementSteering::apply(unsigned long long effectiveStep) {
    // Each registered proxy has one scalar. NaN denotes a control with no pending edit.
    std::vector<double> edits(controls_m.size(), std::numeric_limits<double>::quiet_NaN());
    if (ippl::Comm->rank() == 0) {
        bool valid = true;
        for (size_t i = 0; i < controls_m.size(); ++i) {
            auto& control      = controls_m[i];
            const double value = control.proposed;
            if (!std::isfinite(value)) valid = false;
            const bool changed = control.mixed ? bool(control.confirm)
                                               : value != control.targets.front().applied;
            if (!changed) continue;
            if (!std::ranges::all_of(control.targets, [value](const Target& target) {
                    return target.parameter.accepts(value);
                }))
                valid = false;
            edits[i] = value;
        }
        if (!valid) {
            if (journal_m.is_open())
                journal_m << std::format("rejected,{},,\n", effectiveStep) << std::flush;
            *ippl::Info << "Rejected non-finite element steering batch before step "
                        << effectiveStep << endl;
            std::ranges::fill(edits, std::numeric_limits<double>::quiet_NaN());
            for (auto& control : controls_m) {
                control.proposed = control.targets.front().applied;
                control.confirm  = false;
            }
        }
    }
    MPI_Bcast(edits.data(), edits.size(), MPI_DOUBLE, 0, ippl::Comm->getCommunicator());
    for (size_t i = 0; i < edits.size(); ++i) {
        if (!std::isfinite(edits[i])) continue;
        auto& control = controls_m[i];
        for (auto& target : control.targets) {
            target.parameter.assign(edits[i]);
            *ippl::Info << std::format(
                    "{} steering step {} {} ({}): {} -> {} {}",
                    control.key.starts_with("RF") ? "RF" : "Magnet", effectiveStep, target.path,
                    control.selector, target.applied, edits[i], target.parameter.unit)
                        << endl;
            target.applied = edits[i];
        }
        control.proposed = edits[i];
        if (journal_m.is_open())
            journal_m << std::format("applied,{},{},{}\n", effectiveStep, control.key, edits[i]) << std::flush;
        control.mixed    = false;
        edited_m         = true;
    }
}
