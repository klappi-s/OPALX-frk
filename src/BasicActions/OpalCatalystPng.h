#ifndef OPALX_OPALCATALYSTPNG_H
#define OPALX_OPALCATALYSTPNG_H

#include "AbstractObjects/Definition.h"
#include <string>
#include <vector>

/// A named image sequence. Definitions have no effect until selected by CATALYST.
class OpalCatalystPng : public Definition {
public:
    struct Output {
        std::string name;
        int interval = 0;  // Inherit EXTRACT_EVERY.
        std::vector<std::string> options;
    };
    OpalCatalystPng();
    OpalCatalystPng* clone(const std::string& name) override {
        return new OpalCatalystPng(name, this);
    }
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
    OpalCatalystPng(const std::string& name, OpalCatalystPng* parent) : Definition(name, parent) {}
    enum { VISUAL_PRESET, PARTICLE_STYLE, FIELD_STYLE, GEOMETRY_STYLE, CAMERA_FIT, CAMERA_ANGLE,
           ZOOM, LAYOUT, RESOLUTION, EXTRACT_EVERY, SIZE };
};
#endif
