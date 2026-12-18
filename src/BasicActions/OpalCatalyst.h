#ifndef OPAL_BASICACTIONS_OPALCATALYST_H
#define OPAL_BASICACTIONS_OPALCATALYST_H

#include "AbstractObjects/Action.h"
#include "BasicActions/OpalCatalystPng.h"

/// Parse CATALYST into the current deck's configuration.
class OpalCatalyst : public Action {
public:
    using Settings                                = opalx::CatalystSettings;
    inline static constexpr auto DIAGNOSTIC_NAMES = Settings::DIAGNOSTIC_NAMES;
    OpalCatalyst();
    void execute() override;
    static void setEnabled(bool enabled);
    static const Settings& settings();

private:
    enum {
        PIPELINE,
        PNG,
        EXTRACT_EVERY,
        GEOMETRY,
        CAMERA_FIT,
        CAMERA_ANGLE,
        ZOOM,
        STEER,
        LIVE_MODE,
        PAUSE_AT,
        SERVICE_PORT,
        WAIT_FOR_CLIENT,
        DIAGNOSTICS,
        DIAGNOSTICS_EVERY,
        VISUAL_PRESET,
        CUSTOM_VIZ_DIR,
        TRAME_FEATURES,
        GEOMETRY_HINTS,
        LIVE_EVERY,
        LIVE_INTERVAL_PS,
        SIZE
    };
};
#endif
