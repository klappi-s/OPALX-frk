#ifndef OPAL_ALGORITHMS_CATALYSTSCENE_H
#define OPAL_ALGORITHMS_CATALYSTSCENE_H

#include "Stream/InSitu/CatalystAdaptor.h"
#include <sys/types.h>
#include <fstream>
#include "PartBunch/PartBunchFwd.h"

namespace opalx {
    void checkCatalystSetup(std::string error);

    class CatalystService {
    public:
        CatalystService() = default;
        CatalystService(const CatalystService&) = delete;
        CatalystService& operator=(const CatalystService&) = delete;
        ~CatalystService();
        void start(const std::string& directory, bool steering);
    private:
        pid_t pid_m = -1;
    };

    /// Append marked particles in laboratory coordinates before tracking compacts their arrays.
    void recordCatalystLosses(const std::string& session, unsigned long long step,
                              size_t bunch, ParticleContainer_t& particles);

    class CatalystDiagnostics {
    public:
        void open(const std::string& session);
        void sample(const PartBunch_t& bunch, unsigned long long step);
    private:
        bool enabled_m = false;
        bool writeCharge_m = false;
        std::ofstream stream_m;
    };

    struct CatalystScene {
        ippl::CatalystAdaptor::Pipeline pipeline;
        std::string liveSession;
        bool needsSelfField = false;
    };

    /// Resolve the style and publish any geometry before the collective Catalyst initialization.
    CatalystScene prepareCatalystScene(bool geometryDescriptionWritten, bool hasSelfField);
}
#endif
