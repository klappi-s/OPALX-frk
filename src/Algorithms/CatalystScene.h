#ifndef OPAL_ALGORITHMS_CATALYSTSCENE_H
#define OPAL_ALGORITHMS_CATALYSTSCENE_H

#include <sys/types.h>
#include <fstream>
#include <span>
#include "Moments/BeamMoments.h"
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

    /// Append marked particles in laboratory coordinates before tracking compacts their arrays.
    void recordCatalystLosses(
            const std::string& session, unsigned long long step, size_t bunch,
            ParticleContainer_t& particles);

    class CatalystDiagnostics {
    public:
        void open(const std::string& session, const CatalystSettings& settings);
        [[nodiscard]] bool due(unsigned long long step) const;
        void sample(
                const PartBunch_t& bunch, unsigned long long step,
                std::span<const moments::BeamMoments> samples);

    private:
        std::vector<size_t> columns_m;
        int interval_m     = 1;
        bool enabled_m     = false;
        bool writeCharge_m = false;
        std::ofstream stream_m;
    };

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
