#ifndef OPALX_CATALYSTSETTINGS_H
#define OPALX_CATALYSTSETTINGS_H

#include <array>
#include <filesystem>
#include <optional>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

namespace opalx {
    /// Visualization configuration copied into the run description before tracking.
    struct CatalystSettings {
        inline static constexpr std::array<std::string_view, 12> DIAGNOSTIC_NAMES{
                "energy", "dE",    "emit_x", "rms_x",        "emit_y", "rms_y",
                "emit_s", "rms_s", "charge", "numParticles", "mean_x", "mean_y"};
        struct Output {
            std::string name;
            int interval = 0;  // Inherit EXTRACT_EVERY.
            std::vector<std::string> options;
        };
        std::optional<bool> enabled;
        std::filesystem::path pipeline = "particles";
        std::string liveMode           = "OFF";
        bool liveEnabled() const { return liveMode != "OFF"; }
        std::string pauseAt;  // Empty keeps the first regularly scheduled Live frame.
        int servicePort   = 0;
        int waitForClient = 0;
        std::vector<size_t> diagnostics{0, 1, 2, 3, 4, 5, 6, 7, 8, 9};
        int diagnosticsEvery = 10;
        bool png             = false;
        std::vector<Output> pngOutputs;
        std::string visualPreset;
        std::filesystem::path customVizDir;  // Empty selects the optional custom_viz directory.
        std::string trameFeatures = "default";
        std::string geometryHints;
        bool pngDue(unsigned long long step) const;
        std::vector<std::string> steer;
        int extractEvery      = 1;
        int liveEvery         = 1;
        double liveIntervalPs = 0.;
        std::vector<std::string> cameraFits{"AUTO"};
        std::vector<double>
                cameraAngles;  // Azimuth/elevation pairs. Empty uses the pipeline default.
        std::vector<double> zoom{1.0};
        void appendCameraArguments(std::vector<std::string>& arguments) const;
        // Omission lets the active Live and PNG scenes request the lattice.
        std::variant<std::monostate, bool, std::filesystem::path> geometry;
    };
}  // namespace opalx
#endif
