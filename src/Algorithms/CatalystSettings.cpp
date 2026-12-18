#include "Algorithms/CatalystSettings.h"
#include "Utilities/OpalException.h"

#include <algorithm>
#include <format>

void opalx::CatalystSettings::appendCameraArguments(std::vector<std::string>& arguments) const {
    if (zoom.size() != 1 && zoom.size() != cameraFits.size()) {
        throw OpalException("CATALYST", "ZOOM expects one value or one per CAMERA_FIT.");
    }
    if (!cameraAngles.empty() && cameraAngles.size() != 2
        && cameraAngles.size() != 2 * cameraFits.size()) {
        throw OpalException(
                "CATALYST",
                "CAMERA_ANGLE expects one azimuth/elevation pair or one per CAMERA_FIT.");
    }
    // Retain the original argument list for existing custom scripts using the defaults.
    if (cameraFits.size() != 1 || cameraFits.front() != "AUTO") {
        arguments.push_back("--camera-fit");
        arguments.insert(arguments.end(), cameraFits.begin(), cameraFits.end());
    }
    if (zoom.size() != 1 || zoom.front() != 1.0) {
        arguments.push_back("--zoom");
        for (const auto value : zoom)
            arguments.push_back(std::format("{}", value));
    }
    for (std::size_t i = 0; i < cameraAngles.size(); i += 2) {
        arguments.push_back(
                std::format("--camera-angle={},{}", cameraAngles[i], cameraAngles[i + 1]));
    }
}

bool opalx::CatalystSettings::pngDue(unsigned long long step) const {
    if (!png) return false;
    if (pngOutputs.empty()) return step % extractEvery == 0;
    return std::ranges::any_of(pngOutputs, [&](const auto& output) {
        return step % (output.interval ? output.interval : extractEvery) == 0;
    });
}
