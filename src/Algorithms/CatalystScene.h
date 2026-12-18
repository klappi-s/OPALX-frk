#ifndef OPAL_ALGORITHMS_CATALYSTSCENE_H
#define OPAL_ALGORITHMS_CATALYSTSCENE_H

#include <sys/types.h>
#include <fstream>
#include "PartBunch/PartBunchFwd.h"
#include "Stream/InSitu/CatalystAdaptor.h"
#include "Track/RunDescription.h"

namespace opalx {
    void checkCatalystSetup(std::string error);

    void signalCatalystEmissionDone(const std::string& session);

    class CatalystService {
    public:
        CatalystService()                                  = default;
        CatalystService(const CatalystService&)            = delete;
        CatalystService& operator=(const CatalystService&) = delete;
        ~CatalystService();
        void start(const std::string& directory, bool steering, const CatalystSettings& settings);

    private:
        pid_t pid_m = -1;
    };

    /// Publish the physical attributes and IDs, excluding migration scratch.
    ippl::ParticleAttributeSelection catalystParticleAttributes(
            const ParticleContainer_t& particles);

    struct CatalystScene {
        ippl::CatalystAdaptor::Pipeline pipeline;
        std::string liveSession;
        bool needsSelfField = false;
    };

    /// Resolve the style and publish any geometry before the collective Catalyst initialization.
    CatalystScene prepareCatalystScene(
            const CatalystSettings& settings, const run::RunContext& context,
            bool geometryDescriptionWritten, bool hasSelfField);
}  // namespace opalx
#endif
