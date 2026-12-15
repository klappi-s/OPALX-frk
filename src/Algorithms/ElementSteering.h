#ifndef OPAL_ALGORITHMS_ELEMENTSTEERING_H
#define OPAL_ALGORITHMS_ELEMENTSTEERING_H

#include <fstream>
#include <map>
#include <memory>
#include <string>
#include <vector>
#include "Algorithms/SteeringParameter.h"
#include "Stream/Steering/Button.h"
#include "Stream/Steering/ProxyWriter.h"

class ElementBase;
namespace ippl {
    class VisRegistryRuntime;
}

namespace opalx {
    /// Binds deck selectors to the physical element clones used by one tracking run.
    class ElementSteering {
    public:
        explicit ElementSteering(double momentumScale) : momentumScale_m(momentumScale) {}
        using Path = std::vector<std::pair<std::string, int>>;
        void enter(const std::string& name, int occurrence, bool leaf);
        void bindElement(std::shared_ptr<ElementBase> element);
        void leave() { path_m.pop_back(); }
        ippl::ProxyWriter::ScalarControls configure(
                const std::vector<std::string>& selectors, ippl::VisRegistryRuntime& registry);
        void openBrowserJournal(const std::string& session);
        void apply(unsigned long long effectiveStep);
        bool hasEdits() const { return edited_m; }

    private:
        struct Target {
            std::string path;
            SteeringParameter parameter;
            double applied;
        };
        struct Control {
            std::string selector;
            std::string key;
            std::vector<Target> targets;
            double proposed = 0;
            bool mixed      = false;
            ippl::Button confirm;
        };
        double momentumScale_m;
        Path path_m;
        std::map<Path, std::shared_ptr<ElementBase>> occurrences_m;
        std::vector<Control> controls_m;
        std::ofstream journal_m;
        bool edited_m = false;
    };
}  // namespace opalx
#endif
