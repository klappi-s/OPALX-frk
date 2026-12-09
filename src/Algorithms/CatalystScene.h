#ifndef OPAL_ALGORITHMS_CATALYSTSCENE_H
#define OPAL_ALGORITHMS_CATALYSTSCENE_H

#include "Stream/InSitu/CatalystAdaptor.h"

namespace opalx {
    void checkCatalystSetup(std::string error);

    struct CatalystScene {
        ippl::CatalystAdaptor::Pipeline pipeline;
        bool needsSelfField = false;
    };

    /// Resolve the style and publish any geometry before the collective Catalyst initialization.
    CatalystScene prepareCatalystScene(bool geometryDescriptionWritten, bool hasSelfField);
}
#endif
