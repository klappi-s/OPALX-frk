#ifndef OPAL_BASICACTIONS_OPALCATALYST_H
#define OPAL_BASICACTIONS_OPALCATALYST_H

#include "AbstractObjects/Action.h"

#include <filesystem>
#include <optional>
#include <string>
#include <variant>
#include <vector>

/// Visualization settings owned by the CATALYST command in the current input deck.
class OpalCatalyst : public Action {
public:
    struct Settings {
        std::optional<bool> enabled;
        std::filesystem::path pipeline = "particles";
        bool live = true;
        bool paraviewAutostart = false;
        bool png = false;
        std::vector<std::string> steer;
        int extractEvery = 1;
        std::vector<std::string> cameraFits{"STYLE"};
        std::vector<double> cameraAngles;  // Azimuth/elevation pairs. Empty uses the pipeline default.
        std::vector<double> zoom{1.0};
        void appendCameraArguments(std::vector<std::string>& arguments) const;
        std::variant<bool, std::filesystem::path> geometry = false;
    };

    OpalCatalyst();
    OpalCatalyst* clone(const std::string& name) override;
    void execute() override;
    static void setEnabled(bool enabled);
    static const Settings& settings();

private:
    enum { PIPELINE, LIVE, PARAVIEW_AUTOSTART, PNG, EXTRACT_EVERY, GEOMETRY, CAMERA_FIT, CAMERA_ANGLE, ZOOM, STEER, SIZE };
    OpalCatalyst(const std::string& name, OpalCatalyst* parent);
    static OpalCatalyst& exemplar();
    Settings settings_m;
};

#endif
