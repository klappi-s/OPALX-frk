#ifndef OPAL_BASICACTIONS_OPALCATALYST_H
#define OPAL_BASICACTIONS_OPALCATALYST_H

#include "AbstractObjects/Action.h"
#include "BasicActions/OpalCatalystPng.h"

#include <array>
#include <filesystem>
#include <string_view>
#include <optional>
#include <string>
#include <variant>
#include <vector>

/// Visualization settings owned by the CATALYST command in the current input deck.
class OpalCatalyst : public Action {
public:
    inline static constexpr std::array<std::string_view, 12> DIAGNOSTIC_NAMES{
        "energy", "dE", "emit_x", "rms_x", "emit_y", "rms_y", "emit_s", "rms_s",
        "charge", "numParticles", "mean_x", "mean_y"};
    struct Settings {
        std::optional<bool> enabled;
        std::filesystem::path pipeline = "particles";
        std::string liveMode = "OFF";
        bool liveEnabled() const { return liveMode != "OFF"; }
        std::string pauseAt;  // Empty keeps the first regularly scheduled Live frame.
        int servicePort = 0;
        int waitForClient = 0;
        std::vector<size_t> diagnostics{0, 1, 2, 3, 4, 5, 6, 7, 8, 9};
        int diagnosticsEvery = 10;
        bool png = false;
        std::vector<OpalCatalystPng::Output> pngOutputs;
        std::string visualPreset;
        std::filesystem::path customVizDir;  // Empty selects the optional custom_viz directory.
        std::string trameFeatures = "default";
        std::string geometryHints;
        bool pngDue(unsigned long long step) const;
        std::vector<std::string> steer;
        int extractEvery = 1;
        int liveEvery = 1;
        double liveIntervalPs = 0.;
        std::vector<std::string> cameraFits{"AUTO"};
        std::vector<double> cameraAngles;  // Azimuth/elevation pairs. Empty uses the pipeline default.
        std::vector<double> zoom{1.0};
        void appendCameraArguments(std::vector<std::string>& arguments) const;
        // Omission lets the active Live and PNG scenes request the lattice.
        std::variant<std::monostate, bool, std::filesystem::path> geometry;
    };

    OpalCatalyst();
    OpalCatalyst* clone(const std::string& name) override;
    void execute() override;
    static void setEnabled(bool enabled);
    static const Settings& settings();

private:
    enum { PIPELINE, PNG, EXTRACT_EVERY, GEOMETRY, CAMERA_FIT, CAMERA_ANGLE, ZOOM, STEER, LIVE_MODE, PAUSE_AT, SERVICE_PORT, WAIT_FOR_CLIENT, DIAGNOSTICS, DIAGNOSTICS_EVERY, VISUAL_PRESET, CUSTOM_VIZ_DIR, TRAME_FEATURES, GEOMETRY_HINTS, LIVE_EVERY, LIVE_INTERVAL_PS, SIZE };
    OpalCatalyst(const std::string& name, OpalCatalyst* parent);
    static OpalCatalyst& exemplar();
    Settings settings_m;
};

#endif
