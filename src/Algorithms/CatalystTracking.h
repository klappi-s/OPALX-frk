#ifndef OPALX_CATALYSTTRACKING_H
#define OPALX_CATALYSTTRACKING_H

#include <memory>
#include <span>
#include <vector>
#include "PartBunch/PartBunchFwd.h"

class ElementBase;
class EmittingSamplers;
class OpalBeamline;

namespace opalx {
    namespace run {
        struct RunDescription;
    }
    namespace moments {
        class BeamMoments;
    }
    namespace spacecharge {
        class SpaceChargeSolver;
    }

    /// One run's Catalyst session. No references into the input parser survive setup.
    class CatalystTracking {
    public:
        static std::unique_ptr<CatalystTracking> create(
                const run::RunDescription& description,
                const std::vector<std::shared_ptr<ElementBase>>& elements);
        ~CatalystTracking();
        void start(
                PartBunch_t& bunch, OpalBeamline& beamline, spacecharge::SpaceChargeSolver& solver);
        bool diagnosticsDue(unsigned long long step) const;
        void sample(const PartBunch_t& bunch, std::span<const moments::BeamMoments> samples);
        void recordLosses(PartBunch_t& bunch);
        void execute(PartBunch_t& bunch, OpalBeamline& beamline, const EmittingSamplers& samplers);
        void finish();

    private:
        explicit CatalystTracking(const run::RunDescription& description);
        struct State;
        std::unique_ptr<State> state_m;
    };
}  // namespace opalx

#endif
