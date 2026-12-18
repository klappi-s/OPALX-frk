#include "BasicActions/OpalCatalyst.h"

#include "AbstractObjects/OpalData.h"
#include "Attributes/Attributes.h"
#include "Utilities/OpalException.h"
#include "Utilities/Util.h"

#include <algorithm>
#include <cmath>
#include <format>
#include <limits>

OpalCatalyst::OpalCatalyst() : Action(SIZE, "CATALYST", "Configure the OPALX Catalyst scene.") {
    itsAttr[PIPELINE] = Attributes::makeString("PIPELINE", "Installed style or pipeline folder.");
    itsAttr[STEER] = Attributes::makeTokenList("STEER", "List of quoted occurrence->attribute selectors.");
    itsAttr[DIAGNOSTICS] = Attributes::makeTokenList("DIAGNOSTICS", "Per-bunch observables to publish to the browser.");
    itsAttr[DIAGNOSTICS_EVERY] = Attributes::makeReal("DIAGNOSTICS_EVERY", "Completed tracking steps between browser diagnostic samples.");
    itsAttr[LIVE_MODE] = Attributes::makePredefinedString(
            "LIVE_MODE", "Select the Live viewer. Defaults to OFF.",
            {"OFF", "MANUAL", "DESKTOP", "PVSERVER", "TRAME"});
    itsAttr[PAUSE_AT] = Attributes::makeUpperCaseString(
        "PAUSE_AT", "Initial desktop or trame pause: START, AFTER_EMISSION or NEVER.");
    itsAttr[SERVICE_PORT] = Attributes::makeReal("SERVICE_PORT", "Local port for the hosted service. Zero selects a free port.");
    itsAttr[WAIT_FOR_CLIENT] = Attributes::makeReal("WAIT_FOR_CLIENT", "Maximum seconds to wait for the first hosted client.");
    itsAttr[PNG] = OpalCatalystPng::selection();
    itsAttr[VISUAL_PRESET] = Attributes::makeString("VISUAL_PRESET", "Initial visual preset for Live and default PNG.");
    itsAttr[CUSTOM_VIZ_DIR] = Attributes::makeString(
        "CUSTOM_VIZ_DIR", "Style and preset directory relative to the main input file, or an absolute path. "
                          "Defaults to the optional custom_viz folder.");
    itsAttr[TRAME_FEATURES] = Attributes::makeString("TRAME_FEATURES", "simple, default, advanced, or a feature list file.");
    itsAttr[GEOMETRY_HINTS] = Attributes::makeString("GEOMETRY_HINTS", "Optional placement groups for generated geometry.");
    itsAttr[LIVE_EVERY] = Attributes::makeReal("LIVE_EVERY", "Live interval in steps.");
    itsAttr[LIVE_INTERVAL_PS] = Attributes::makeReal("LIVE_INTERVAL_PS", "Live interval in picoseconds.");
    itsAttr[EXTRACT_EVERY] = Attributes::makeReal("EXTRACT_EVERY", "PNG interval in global steps.");
    itsAttr[GEOMETRY] = Attributes::makeTokenList("GEOMETRY", "Omit for automatic selection, or specify TRUE, FALSE or a quoted VTM path.");
    itsAttr[CAMERA_FIT] = Attributes::makeUpperCaseStringArray(
            "CAMERA_FIT", "Initial camera fit for each view, AUTO, BEAM or SCENE in panel order.");
    itsAttr[CAMERA_ANGLE] = Attributes::makeRealArray(
            "CAMERA_ANGLE", "Azimuth and elevation in degrees, one pair for all views or one per fit. "
                            "Azimuth turns from -Z toward -X; positive elevation is toward +Y.");
    itsAttr[ZOOM] = Attributes::makeRealArray(
            "ZOOM", "Positive magnification for all views or one value per camera fit.");
    registerOwnership(AttributeHandler::COMMAND);
}

OpalCatalyst::OpalCatalyst(const std::string& name, OpalCatalyst* parent) : Action(name, parent) {}

OpalCatalyst* OpalCatalyst::clone(const std::string& name) { return new OpalCatalyst(name, this); }

OpalCatalyst& OpalCatalyst::exemplar() {
    auto* command = dynamic_cast<OpalCatalyst*>(OpalData::getInstance()->find("CATALYST"));
    if (!command) throw OpalException("CATALYST", "The Catalyst command is not registered.");
    return *command;
}

const OpalCatalyst::Settings& OpalCatalyst::settings() {
    static const Settings defaults;
    const auto* command = dynamic_cast<OpalCatalyst*>(OpalData::getInstance()->find("CATALYST"));
    return command ? command->settings_m : defaults;
}

void OpalCatalyst::setEnabled(bool enabled) {
#ifndef IPPL_ENABLE_CATALYST
    if (enabled) {
        throw OpalException("OPTION", "ENABLE_CATALYST_VIZ requires OPALX_ENABLE_CATALYST=ON.");
    }
#endif
    exemplar().settings_m.enabled = enabled;
}

void OpalCatalyst::Settings::appendCameraArguments(std::vector<std::string>& arguments) const {
    if (zoom.size() != 1 && zoom.size() != cameraFits.size()) {
        throw OpalException("CATALYST", "ZOOM expects one value or one per CAMERA_FIT.");
    }
    if (!cameraAngles.empty() && cameraAngles.size() != 2 && cameraAngles.size() != 2 * cameraFits.size()) {
        throw OpalException("CATALYST", "CAMERA_ANGLE expects one azimuth/elevation pair or one per CAMERA_FIT.");
    }
    // Retain the original argument list for existing custom scripts using the defaults.
    if (cameraFits.size() != 1 || cameraFits.front() != "AUTO") {
        arguments.push_back("--camera-fit");
        arguments.insert(arguments.end(), cameraFits.begin(), cameraFits.end());
    }
    if (zoom.size() != 1 || zoom.front() != 1.0) {
        arguments.push_back("--zoom");
        for (const auto value : zoom) arguments.push_back(std::format("{}", value));
    }
    for (std::size_t i = 0; i < cameraAngles.size(); i += 2) {
        arguments.push_back(std::format("--camera-angle={},{}", cameraAngles[i], cameraAngles[i + 1]));
    }
}

bool OpalCatalyst::Settings::pngDue(unsigned long long step) const {
    if (!png) return false;
    if (pngOutputs.empty()) return step % extractEvery == 0;
    return std::ranges::any_of(pngOutputs, [&](const auto& output) {
        return step % (output.interval ? output.interval : extractEvery) == 0;
    });
}

void OpalCatalyst::execute() {
    auto next = settings();
    if (!next.enabled.has_value()) next.enabled = false;
    if (itsAttr[PIPELINE]) next.pipeline = Attributes::getString(itsAttr[PIPELINE]);
    if (itsAttr[LIVE_MODE]) next.liveMode = Attributes::getString(itsAttr[LIVE_MODE]);
    if (itsAttr[PAUSE_AT]) {
        next.pauseAt = Attributes::getString(itsAttr[PAUSE_AT]);
        if (next.pauseAt != "START" && next.pauseAt != "AFTER_EMISSION" && next.pauseAt != "NEVER")
            throw OpalException("CATALYST", "PAUSE_AT expects START, AFTER_EMISSION or NEVER.");
    }
    auto integerOption = [&](auto index, int maximum, int& value) {
        if (!itsAttr[index]) return;
        const auto input = Attributes::getReal(itsAttr[index]);
        if (!(input >= 0 && input <= maximum && input == std::floor(input))) {
            throw OpalException("CATALYST", index == SERVICE_PORT
                ? "SERVICE_PORT expects an integer from 0 to 65535."
                : "WAIT_FOR_CLIENT expects a nonnegative integer number of seconds.");
        }
        value = static_cast<int>(input);
    };
    integerOption(SERVICE_PORT, 65535, next.servicePort);
    integerOption(WAIT_FOR_CLIENT, std::numeric_limits<int>::max(), next.waitForClient);
    if (itsAttr[DIAGNOSTICS]) {
        next.diagnostics.clear();
        auto tokens = Attributes::getTokenList(itsAttr[DIAGNOSTICS]);
        if (tokens.size() < 2 || !tokens.front().isDel('{') || !tokens.back().isDel('}'))
            throw OpalException("CATALYST", "DIAGNOSTICS expects a list of quoted column names in braces.");
        tokens.pop_front();
        tokens.pop_back();
        while (!tokens.empty()) {
            if (!tokens.front().isString())
                throw OpalException("CATALYST", "Expected a quoted diagnostic name.");
            auto name = tokens.front().getString();
            tokens.pop_front();
            const auto match = std::ranges::find_if(DIAGNOSTIC_NAMES, [&](auto column) {
                return Util::toUpper(std::string(column)) == Util::toUpper(name);
            });
            if (match == DIAGNOSTIC_NAMES.end())
                throw OpalException("CATALYST", "Unknown beam diagnostic: " + name);
            const auto index = static_cast<size_t>(match - DIAGNOSTIC_NAMES.begin());
            if (std::ranges::find(next.diagnostics, index) == next.diagnostics.end())
                next.diagnostics.push_back(index);
            if (tokens.empty()) break;
            if (!tokens.front().isDel(',') || tokens.size() == 1)
                throw OpalException("CATALYST", "Expected a comma and another diagnostic name.");
            tokens.pop_front();
        }
    }
    if (itsAttr[DIAGNOSTICS_EVERY]) {
        const double interval = Attributes::getReal(itsAttr[DIAGNOSTICS_EVERY]);
        if (!(interval >= 1 && interval <= std::numeric_limits<int>::max() && interval == std::floor(interval)))
            throw OpalException("CATALYST", "DIAGNOSTICS_EVERY expects a positive integer.");
        next.diagnosticsEvery = static_cast<int>(interval);
    }
    if (itsAttr[STEER]) {
        auto tokens = Attributes::getTokenList(itsAttr[STEER]);
        if (tokens.size() < 2 || !tokens.front().isDel('{') || !tokens.back().isDel('}'))
            throw OpalException("CATALYST", "STEER expects a list of quoted selectors in braces.");
        tokens.pop_front();
        tokens.pop_back();
        next.steer.clear();
        while (!tokens.empty()) {
            if (!tokens.front().isString() || tokens.front().getString().empty())
                throw OpalException("CATALYST", "Expected a quoted occurrence->attribute selector.");
            next.steer.push_back(Util::toUpper(tokens.front().getString()));
            tokens.pop_front();
            if (tokens.empty()) break;
            if (!tokens.front().isDel(',') || tokens.size() == 1)
                throw OpalException("CATALYST", "Expected a comma followed by another STEER selector.");
            tokens.pop_front();
        }
    }
    if (itsAttr[PNG]) {
        next.png = Attributes::getBool(itsAttr[PNG]);
        next.pngOutputs = OpalCatalystPng::selected(itsAttr[PNG]);
    }
    if (itsAttr[VISUAL_PRESET]) next.visualPreset = Attributes::getString(itsAttr[VISUAL_PRESET]);
    if (itsAttr[CUSTOM_VIZ_DIR]) {
        next.customVizDir = Attributes::getString(itsAttr[CUSTOM_VIZ_DIR]);
        if (next.customVizDir.empty())
            throw OpalException("CATALYST", "CUSTOM_VIZ_DIR requires a directory path.");
    }
    if (itsAttr[TRAME_FEATURES]) next.trameFeatures = Attributes::getString(itsAttr[TRAME_FEATURES]);
    if (itsAttr[GEOMETRY_HINTS]) next.geometryHints = Attributes::getString(itsAttr[GEOMETRY_HINTS]);
    if (itsAttr[LIVE_EVERY] && itsAttr[LIVE_INTERVAL_PS])
        throw OpalException("CATALYST", "Choose either LIVE_EVERY or LIVE_INTERVAL_PS.");
    if (itsAttr[LIVE_EVERY]) {
        const double interval = Attributes::getReal(itsAttr[LIVE_EVERY]);
        if (!(interval >= 1 && interval <= std::numeric_limits<int>::max()) || interval != std::floor(interval))
            throw OpalException("CATALYST", "LIVE_EVERY must be a positive integer.");
        next.liveEvery = static_cast<int>(interval);
        next.liveIntervalPs = 0.;
    }
    if (itsAttr[LIVE_INTERVAL_PS]) {
        next.liveIntervalPs = Attributes::getReal(itsAttr[LIVE_INTERVAL_PS]);
        if (!std::isfinite(next.liveIntervalPs) || next.liveIntervalPs * 1.e-12 <= 0.)
            throw OpalException("CATALYST", "LIVE_INTERVAL_PS must be positive.");
        next.liveEvery = 1;
    }
    if (itsAttr[EXTRACT_EVERY]) {
        const double interval = Attributes::getReal(itsAttr[EXTRACT_EVERY]);
        if (!(interval >= 1 && interval <= std::numeric_limits<int>::max())
                || interval != std::floor(interval)) {
            throw OpalException("CATALYST", "EXTRACT_EVERY must be a positive integer.");
        }
        next.extractEvery = static_cast<int>(interval);
    }
    if (itsAttr[CAMERA_FIT]) {
        next.cameraFits = OpalCatalystPng::cameraFits(itsAttr[CAMERA_FIT]);
    }
    if (itsAttr[CAMERA_ANGLE]) {
        next.cameraAngles = Attributes::getRealArray(itsAttr[CAMERA_ANGLE]);
        if (next.cameraAngles.empty() || next.cameraAngles.size() % 2 != 0) {
            throw OpalException("CATALYST", "CAMERA_ANGLE needs complete {azimuth,elevation} pairs in degrees.");
        }
        for (std::size_t i = 0; i < next.cameraAngles.size(); i += 2) {
            if (!std::isfinite(next.cameraAngles[i]) || !std::isfinite(next.cameraAngles[i + 1])
                    || std::abs(next.cameraAngles[i + 1]) > 90) {
                throw OpalException("CATALYST", "CAMERA_ANGLE needs finite angles and elevation between -90 and 90 degrees.");
            }
        }
    }
    if (itsAttr[ZOOM]) {
        next.zoom = Attributes::getRealArray(itsAttr[ZOOM]);
        if (next.zoom.empty()) throw OpalException("CATALYST", "ZOOM needs at least one value.");
        for (const auto value : next.zoom) {
            if (!std::isfinite(value) || value <= 0.0) {
                throw OpalException("CATALYST", "Each ZOOM must be finite and greater than zero.");
            }
        }
    }
    if (itsAttr[GEOMETRY]) {
        const auto tokens = Attributes::getTokenList(itsAttr[GEOMETRY]);
        if (tokens.size() == 1 && tokens.front().isString() && !tokens.front().getString().empty()) {
            next.geometry = std::filesystem::path(tokens.front().getString());
        } else if (tokens.size() == 1 && (tokens.front().isKey("TRUE") || tokens.front().isKey("FALSE"))) {
            next.geometry = tokens.front().isKey("TRUE");
        } else {
            throw OpalException("CATALYST", "GEOMETRY expects TRUE, FALSE or a quoted VTM path.");
        }
    }
    exemplar().settings_m = std::move(next);
}
