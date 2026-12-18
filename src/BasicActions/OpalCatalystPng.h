#ifndef OPALX_OPALCATALYSTPNG_H
#define OPALX_OPALCATALYSTPNG_H

#include <string>
#include <vector>
#include "AbstractObjects/Definition.h"
#include "Algorithms/CatalystSettings.h"

/// A named image sequence. Definitions have no effect until selected by CATALYST.
class OpalCatalystPng : public Definition {
public:
    using Output = opalx::CatalystSettings::Output;
    OpalCatalystPng();
    bool canReplaceBy(Object* other) override {
        return dynamic_cast<OpalCatalystPng*>(other) != nullptr;
    }
    Attribute* findAttribute(const std::string& name) override;
    const Attribute* findAttribute(const std::string& name) const override;
    void execute() override {}
    Output resolve(const std::string& name) const;
    static Attribute selection();
    static std::vector<std::string> cameraFits(const Attribute& attr);
    static std::vector<Output> selected(const Attribute& attr);

private:
    enum {
        VISUAL_PRESET,
        PARTICLE_STYLE,
        FIELD_STYLE,
        GEOMETRY_STYLE,
        CAMERA_FIT,
        CAMERA_ANGLE,
        ZOOM,
        LAYOUT,
        RESOLUTION,
        EXTRACT_EVERY,
        SIZE
    };
};
#endif
