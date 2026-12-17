#include "BasicActions/OpalCatalystPng.h"
#include "AbstractObjects/Expressions.h"
#include "AbstractObjects/OpalData.h"
#include "Attributes/Attributes.h"
#include "Attributes/Bool.h"
#include "Expressions/SValue.h"
#include "OpalParser/Statement.h"
#include "Utilities/OpalException.h"
#include "Utilities/Util.h"

#include <algorithm>
#include <cmath>
#include <format>
#include <limits>
#include <set>

namespace {
    // Preserve normal logical expressions, including references and deferred evaluation.
    class NamedOutputs final : public Expressions::SValue<bool> {
    public:
        explicit NamedOutputs(std::vector<std::string> names)
            : SValue(!names.empty()), names_m(std::move(names)) {}
        NamedOutputs* clone() const override { return new NamedOutputs(names_m); }
        std::vector<std::string> names_m;
    };

    class PngSelection final : public Attributes::Bool {
    public:
        PngSelection() : Bool("PNG", "Logical expression or list of CATALYST_PNG objects.") {}
        void parse(Attribute& attr, Statement& statement, bool eval) const override {
            if (!statement.delimiter('{')) return Bool::parse(attr, statement, eval);
            std::vector<std::string> names;
            if (!statement.delimiter('}')) {
                do {
                    names.push_back(Expressions::parseString(statement, "Expected a CATALYST_PNG name."));
                } while (statement.delimiter(','));
                Expressions::parseDelimiter(statement, '}');
            }
            attr.set(new NamedOutputs(std::move(names)));
        }
    };
}

Attribute OpalCatalystPng::selection() { return Attribute(new PngSelection(), nullptr); }

std::vector<OpalCatalystPng::Output> OpalCatalystPng::selected(const Attribute& attr) {
    std::vector<Output> outputs;
    if (auto* list = dynamic_cast<NamedOutputs*>(&attr.getBase())) {
        std::set<std::string> unique;
        for (const auto& raw : list->names_m) {
            auto name = Util::toUpper(raw);
            if (name.empty() || name == "CATALYST_PNG" ||
                name.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-") != std::string::npos ||
                name.front() == '.')
                throw OpalException("CATALYST", "Invalid PNG output name " + name);
            if (!unique.insert(name).second)
                throw OpalException("CATALYST", "Duplicate PNG output " + name);
            auto* output = dynamic_cast<OpalCatalystPng*>(OpalData::getInstance()->find(name));
            if (!output) throw OpalException("CATALYST", "Expected a defined CATALYST_PNG object for " + name);
            outputs.push_back(output->resolve(name));
        }
    }
    return outputs;
}

OpalCatalystPng::OpalCatalystPng()
    : Definition(SIZE, "CATALYST_PNG", "Define a named Catalyst PNG image sequence.") {
    itsAttr[VISUAL_PRESET] = Attributes::makeString("VISUAL_PRESET", "Shared visual preset.");
    itsAttr[PARTICLES] = Attributes::makeString("PARTICLES", "Particle style or OFF.");
    itsAttr[FIELDS] = Attributes::makeString("FIELDS", "Field style or OFF.");
    itsAttr[GEOMETRY_STYLE] = Attributes::makeString("GEOMETRY_STYLE", "Geometry style or OFF.");
    itsAttr[CAMERA_FIT] = Attributes::makeUpperCaseStringArray("CAMERA_FIT", "STYLE or SCENE per panel.");
    itsAttr[CAMERA_ANGLE] = Attributes::makeRealArray("CAMERA_ANGLE", "Azimuth and elevation pairs in degrees.");
    itsAttr[ZOOM] = Attributes::makeRealArray("ZOOM", "Positive camera magnification.");
    itsAttr[RESOLUTION] = Attributes::makeRealArray("RESOLUTION", "Total image width and height in pixels.");
    itsAttr[EXTRACT_EVERY] = Attributes::makeReal("EXTRACT_EVERY", "Step interval for this sequence.");
    registerOwnership(AttributeHandler::STATEMENT);
}

OpalCatalystPng::Output OpalCatalystPng::resolve(const std::string& name) const {
    Output output{name, 0, {}};
    auto stringOption = [&](int index, std::string key) {
        if (itsAttr[index]) output.options.push_back(key + "=" + Attributes::getString(itsAttr[index]));
    };
    stringOption(VISUAL_PRESET, "preset");
    stringOption(PARTICLES, "particles");
    stringOption(FIELDS, "fields");
    stringOption(GEOMETRY_STYLE, "geometry");
    if (itsAttr[CAMERA_FIT])
        for (auto& fit : Attributes::getStringArray(itsAttr[CAMERA_FIT]))
            output.options.push_back("fit=" + fit);
    auto numbers = [&](int index, std::string key) {
        if (itsAttr[index])
            for (double value : Attributes::getRealArray(itsAttr[index]))
                output.options.push_back(std::format("{}={}", key, value));
    };
    numbers(CAMERA_ANGLE, "angle");
    numbers(ZOOM, "zoom");
    numbers(RESOLUTION, "resolution");
    if (itsAttr[EXTRACT_EVERY]) {
        const double n = Attributes::getReal(itsAttr[EXTRACT_EVERY]);
        if (!(n >= 1 && n <= std::numeric_limits<int>::max() && std::floor(n) == n))
            throw OpalException("CATALYST_PNG", name + " requires a positive integer EXTRACT_EVERY.");
        output.interval = static_cast<int>(n);
    }
    return output;
}
