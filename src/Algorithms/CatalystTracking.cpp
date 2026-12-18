#ifdef IPPL_ENABLE_CATALYST
#include "Algorithms/CatalystTracking.h"

#include "Algorithms/CatalystScene.h"
#include "Algorithms/ElementSteering.h"
#include "Algorithms/ElementVizRegistry.h"
#include "Distribution/EmittingSamplers.h"
#include "Elements/OpalBeamline.h"
#include "PartBunch/PartBunch.h"
#include "Physics/Physics.h"
#include "SpaceCharge/CartesianPIC3D/CartesianPIC3DAlgorithm.h"
#include "SpaceCharge/CartesianPIC3D/CartesianPIC3DFieldStorage.h"
#include "SpaceCharge/SpaceChargeSolver.h"
#include "Stream/InSitu/CatalystAdaptor.h"
#include "Utilities/OpalException.h"

#include <cmath>
#include <cstdlib>
#include <format>
#include <limits>

namespace {
    bool usedParaViewSession = false;

    ippl::TransformData particleTransform(const CoordinateSystemTrafo& toLab) {
        auto rowsFromMatrix = [](const matrix3x3_t& m) {
            return std::array<Vector_t<double, 3>, 3>{
                    Vector_t<double, 3>(m(0, 0), m(0, 1), m(0, 2)),
                    Vector_t<double, 3>(m(1, 0), m(1, 1), m(1, 2)),
                    Vector_t<double, 3>(m(2, 0), m(2, 1), m(2, 2))};
        };
        const auto invToLab = toLab.inverted();
        ippl::TransformData td;
        td.origin    = toLab.getOrigin();
        td.rows      = rowsFromMatrix(toLab.getRotationMatrix());
        td.invOrigin = invToLab.getOrigin();
        td.invRows   = rowsFromMatrix(invToLab.getRotationMatrix());
        return td;
    }
}  // namespace

namespace opalx {
    struct CatalystTracking::State {
        CatalystSettings settings;
        run::RunContext context;
        CatalystService liveService;
        CatalystDiagnostics diagnostics;
        std::unique_ptr<ElementSteering> steering;
        std::unique_ptr<ElementVizRegistry> elementFields;
        std::unique_ptr<ippl::CatalystAdaptor> adaptor;
        std::vector<std::pair<size_t, ippl::ParticleChannelHandle>> handles;
        int callbackEvery   = 1;
        double nextLiveTime = 0.;
        bool firstLive      = false;
        std::string liveSession;
    };

    CatalystTracking::CatalystTracking(const run::RunDescription& description)
        : state_m(std::make_unique<State>()) {
        state_m->settings = description.catalyst;
        state_m->context  = description.context;
    }

    CatalystTracking::~CatalystTracking() = default;

    std::unique_ptr<CatalystTracking> CatalystTracking::create(
            const run::RunDescription& description,
            const std::vector<std::shared_ptr<ElementBase>>& elements) {
        const auto& vizSettings = description.catalyst;
        const bool fromDeck     = vizSettings.enabled.has_value();
        const bool live         = vizSettings.enabled.value_or(false) && vizSettings.liveEnabled();
        if (live && (vizSettings.servicePort || vizSettings.waitForClient)
            && vizSettings.liveMode != "PVSERVER" && vizSettings.liveMode != "TRAME") {
            throw OpalException(
                    "CATALYST", "SERVICE_PORT and WAIT_FOR_CLIENT require PVSERVER or TRAME.");
        }
        const char* envVis   = std::getenv("IPPL_CATALYST_VIS");
        const bool visualize = fromDeck ? (*vizSettings.enabled && (vizSettings.png || live))
                                        : (envVis && std::string_view(envVis) == "ON");
        if (!visualize) return {};
        if (usedParaViewSession) {
            throw OpalException(
                    "CATALYST",
                    "ParaView supports one Catalyst session per OPALX process. "
                    "Enable visualization on one TRACK block or launch separate runs.");
        }
        auto session = std::unique_ptr<CatalystTracking>(new CatalystTracking(description));
        if (live && !vizSettings.steer.empty()) {
            auto steering = std::make_unique<ElementSteering>(description.context.p0 / Physics::c);
            // The construction order still matches the input, even after beamline placement.
            if (description.line.elements.size() != elements.size())
                throw OpalException("CATALYST", "Tracked elements do not match LINE occurrences.");
            for (size_t i = 0; i < elements.size(); ++i)
                steering->bindElement(description.line.elements[i].path, elements[i]);
            session->state_m->steering = std::move(steering);
        }
        return session;
    }

    void CatalystTracking::start(
            PartBunch_t& bunch, OpalBeamline& beamline, spacecharge::SpaceChargeSolver& solver) {
        auto& state             = *state_m;
        const auto& vizSettings = state.settings;
        const bool fromDeck     = vizSettings.enabled.has_value();
        auto& adaptor           = state.adaptor;
        auto& liveSession       = state.liveSession;
        state.nextLiveTime      = bunch.getT();
        state.firstLive =
                vizSettings.liveEnabled()
                && (vizSettings.pauseAt == "AFTER_EMISSION" || vizSettings.pauseAt == "START");
        bool publishMesh   = false;
        bool elementFields = false;
        auto* pic     = dynamic_cast<spacecharge::CartesianPIC3DAlgorithm*>(&solver.algorithm());
        auto* fields  = pic ? pic->selfFields() : nullptr;
        auto steerReg = ippl::MakeVisRegistryRuntimePtr();
        if (fromDeck) {
            ippl::ProxyWriter::ScalarControls labels;
            if (state.steering) labels = state.steering->configure(vizSettings.steer, *steerReg);
            auto scene = opalx::prepareCatalystScene(
                    vizSettings, state.context, beamline.geometryDescriptionWritten(),
                    fields != nullptr);
            scene.pipeline.steer          = bool(state.steering);
            scene.pipeline.steeringLabels = std::move(labels);
            liveSession                   = std::move(scene.liveSession);
            publishMesh                   = scene.needsSelfField;
            if (vizSettings.liveMode == "TRAME") {
                state.diagnostics.open(liveSession, vizSettings);
                if (state.steering) state.steering->openBrowserJournal(liveSession);
                scene.pipeline.arguments.push_back("--browser-bunches");
                const auto& containers = bunch.getParticleContainers();
                for (size_t index = 0; index < containers.size(); ++index)
                    if (containers[index])
                        scene.pipeline.arguments.push_back(std::to_string(index));
                for (size_t index = 0; index < containers.size(); ++index)
                    if (containers[index])
                        scene.pipeline.arguments.push_back(
                                std::format(
                                        "--browser-charge={}",
                                        containers[index]->getChargePerParticle()));
                if (fields) {
                    publishMesh = true;
                    scene.pipeline.arguments.push_back("--browser-self-field");
                }
            }
            adaptor = std::make_unique<ippl::CatalystAdaptor>(std::move(scene.pipeline));
        } else {
            const char* envFields    = std::getenv("OPALX_CATALYST_FIELDS");
            const std::string fields = envFields ? envFields : "";
            elementFields = fields == "ON" || fields == "1" || fields == "TRUE" || fields == "YES";
            publishMesh   = elementFields;
            const char* frequency = std::getenv("OPALX_CATALYST_LIVE_FREQ");
            state.callbackEvery   = frequency ? std::max(1, std::atoi(frequency)) : 1;
            adaptor               = std::make_unique<ippl::CatalystAdaptor>();
        }
        // Register particle channels — one per container (supports multi-bunch).
        // Each gets its own transform for bunch-frame visualization.
        const auto& containers = bunch.getParticleContainers();
        for (size_t i = 0; i < containers.size(); ++i) {
            if (!containers[i]) continue;
            const auto td = particleTransform(containers[i]->getToLabTrafo());
            auto name     = "particle_bunch_" + std::to_string(i);
            auto handle   = adaptor->addParticleChannel(name, *containers[i]).setTransform(td);
            adaptor->setParticleAttributeSelection(
                    name, opalx::catalystParticleAttributes(*containers[i]));
            state.handles.emplace_back(i, handle);
        }

        // Register a single mesh block inside the first particle multimesh
        // so each bunch is self-contained (particles + boundingbox + transform + mesh).
        // Self-fields (if solver active) and external element fields are added
        // as arrays on this one mesh block.
        if (publishMesh) {
            auto& domain = bunch.cartesianDomain();
            auto meshCh  = adaptor->addMeshBlock<3>(
                    "particle_bunch_0", "mesh", domain.mesh(), domain.layout(),
                    /*nghost=*/1, /*useGhostMasks=*/false);

            if (fields) {
                meshCh.addArray("E_self", fields->electricField());
                meshCh.addArray("rho", fields->chargeDensity());
            }
            if (elementFields) {
                state.elementFields = std::make_unique<opalx::ElementVizRegistry>();
                state.elementFields->createFields(beamline, bunch);
                state.elementFields->forEachField([&meshCh](const std::string& name, auto& field) {
                    meshCh.addArray(name, field);
                });
            }
        }

        adaptor->Initialize(steerReg);
        conduit_cpp::Node about;
        if (catalyst_about(conduit_cpp::c_node(&about)) == catalyst_status_ok
            && about.has_path("catalyst/implementation")) {
            usedParaViewSession = about["catalyst/implementation"].as_string() == "paraview";
        }
        state.liveService.start(liveSession, bool(state.steering), vizSettings);
    }

    bool CatalystTracking::diagnosticsDue(unsigned long long step) const {
        return state_m->diagnostics.due(step);
    }

    void CatalystTracking::sample(
            const PartBunch_t& bunch, std::span<const moments::BeamMoments> samples) {
        state_m->diagnostics.sample(bunch, bunch.getGlobalTrackStep() + 1, samples);
    }

    void CatalystTracking::recordLosses(PartBunch_t& bunch) {
        if (state_m->settings.liveMode != "TRAME") return;
        const auto& containers = bunch.getParticleContainers();
        for (size_t i = 0; i < containers.size(); ++i) {
            if (containers[i])
                recordCatalystLosses(
                        state_m->liveSession, bunch.getGlobalTrackStep() + 1, i, *containers[i]);
        }
    }

    void CatalystTracking::execute(
            PartBunch_t& bunch, OpalBeamline& beamline, const EmittingSamplers& samplers) {
        auto& state              = *state_m;
        const auto& vizSettings  = state.settings;
        const bool afterEmission = vizSettings.pauseAt == "AFTER_EMISSION";
        const bool live          = vizSettings.liveEnabled();
        const bool fromDeck      = vizSettings.enabled.has_value();
        const auto emissionDone  = [&] {
            return !samplers.spaceChargeEmissionProgress(bunch.getT(), true).active;
        };
        const auto step = bunch.getGlobalTrackStep();
        // Test the schedule before preparing any particle or field channels. All ranks
        // use the same accepted step and simulation time, including boundary substeps.
        const bool timed = vizSettings.liveIntervalPs > 0.;
        // The samplers use global birth inventories or the common simulation time.
        // A particle lost during emission must not delay the first Live frame.
        const bool scheduled =
                timed ? bunch.getT() >= state.nextLiveTime : step % vizSettings.liveEvery == 0;
        const bool publish =
                live && (state.firstLive ? (!afterEmission || emissionDone()) : scheduled);
        const bool due =
                fromDeck ? publish || vizSettings.pngDue(step) : step % state.callbackEvery == 0;
        if (!due) return;
        if (state.firstLive && publish) {
            if (afterEmission && vizSettings.png)
                opalx::signalCatalystEmissionDone(state.liveSession);
            state.firstLive = false;
        }
        if (timed && publish) {
            const double interval = vizSettings.liveIntervalPs * 1.e-12;
            const double elapsed  = bunch.getT() - state.nextLiveTime;
            state.nextLiveTime += (std::floor(elapsed / interval) + 1.) * interval;
        }
        // Update the bunch-frame transform on each particle channel
        // so ParaView can transform geometry into the bunch frame.
        const auto& containers = bunch.getParticleContainers();
        for (auto& [i, handle] : state.handles) {
            if (!handle || i >= containers.size() || !containers[i]) continue;
            handle.setTransform(particleTransform(containers[i]->getToLabTrafo()));
        }
        if (state.elementFields) state.elementFields->sampleDynamic(beamline, bunch);
        if (step > std::numeric_limits<int>::max()) {
            throw OpalException("CATALYST", "Global step exceeds the IPPL Catalyst cycle range.");
        }
        state.adaptor->Execute(static_cast<int>(step), fromDeck ? bunch.getT() : double(step));
        if (state.steering) state.steering->apply(step + 1);
    }

    void CatalystTracking::finish() { state_m->adaptor->Finalize(); }
}  // namespace opalx
#endif
