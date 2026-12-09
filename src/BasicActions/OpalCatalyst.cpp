#include "BasicActions/OpalCatalyst.h"

#include "AbstractObjects/OpalData.h"
#include "Attributes/Attributes.h"
#include "Utilities/OpalException.h"
#include "Utilities/Util.h"

#include <cmath>
#include <format>
#include <limits>

OpalCatalyst::OpalCatalyst() : Action(SIZE, "CATALYST", "Configure the OPALX Catalyst scene.") {
    itsAttr[PIPELINE] = Attributes::makeString("PIPELINE", "Installed style or pipeline folder.");
    itsAttr[STEER] = Attributes::makeTokenList("STEER", "List of quoted occurrence->attribute selectors.");
    itsAttr[LIVE] = Attributes::makeBool("LIVE", "Enable the Catalyst Live connection.");
    itsAttr[PARAVIEW_AUTOSTART] = Attributes::makeBool(
            "PARAVIEW_AUTOSTART", "Open a local ParaView Live desktop with the selected scene.");
    itsAttr[PNG] = Attributes::makeBool("PNG", "Write images of the selected scene.");
    itsAttr[EXTRACT_EVERY] = Attributes::makeReal("EXTRACT_EVERY", "PNG interval in global steps.");
    itsAttr[GEOMETRY] = Attributes::makeTokenList("GEOMETRY", "TRUE, FALSE or a quoted VTM path.");
    itsAttr[CAMERA_FIT] = Attributes::makeUpperCaseStringArray(
            "CAMERA_FIT", "Initial camera fit for each view, STYLE or SCENE, left to right.");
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
    if (cameraFits.size() != 1 || cameraFits.front() != "STYLE") {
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

void OpalCatalyst::execute() {
    auto next = settings();
    if (!next.enabled.has_value()) next.enabled = false;
    if (itsAttr[PIPELINE]) next.pipeline = Attributes::getString(itsAttr[PIPELINE]);
    if (itsAttr[LIVE]) next.live = Attributes::getBool(itsAttr[LIVE]);
    if (itsAttr[PARAVIEW_AUTOSTART]) next.paraviewAutostart = Attributes::getBool(itsAttr[PARAVIEW_AUTOSTART]);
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
    if (itsAttr[PNG]) next.png = Attributes::getBool(itsAttr[PNG]);
    if (itsAttr[EXTRACT_EVERY]) {
        const double interval = Attributes::getReal(itsAttr[EXTRACT_EVERY]);
        if (!(interval >= 1 && interval <= std::numeric_limits<int>::max())
                || interval != std::floor(interval)) {
            throw OpalException("CATALYST", "EXTRACT_EVERY must be a positive integer.");
        }
        next.extractEvery = static_cast<int>(interval);
    }
    if (itsAttr[CAMERA_FIT]) {
        next.cameraFits = Attributes::getStringArray(itsAttr[CAMERA_FIT]);
        if (next.cameraFits.empty()) throw OpalException("CATALYST", "CAMERA_FIT needs at least one view.");
        for (const auto& fit : next.cameraFits) {
            if (fit != "STYLE" && fit != "SCENE") {
                throw OpalException("CATALYST", "Unknown CAMERA_FIT '" + fit + "'. Choose STYLE or SCENE.");
            }
        }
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
