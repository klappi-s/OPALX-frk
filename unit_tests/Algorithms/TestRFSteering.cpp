// Check physical RF occurrence selection and shared controls on each tracking rank.
#include <gtest/gtest.h>
#include <algorithm>
#include <cmath>
#include <format>
#include <cstdlib>
#include <filesystem>
#include <unistd.h>
#include "Algorithms/ElementSteering.h"
#include "BeamlineCore/RFCavityRep.h"
#include "Stream/InSitu/CatalystAdaptor.h"
#include "Stream/Registry/VisRegistryRuntime.h"
#include "Utilities/OpalException.h"

namespace {
    struct Lattice {
        opalx::ElementSteering steering{1.0};
        ippl::VisRegistryRuntime registry;
        std::vector<std::shared_ptr<RFCavityRep>> cavities;

        Lattice() {
            for (int cell = 1; cell <= 2; ++cell) {
                steering.enter("CELL", cell, false);
                for (int index = 1; index <= 2; ++index) {
                    auto cavity = std::make_shared<RFCavityRep>("CAV");
                    cavity->setCavityType("IDEAL");
                    cavity->getGeometry().setElementLength(0.2);
                    cavity->setAperture(ApertureType::RECTANGULAR, {0.1, 0.1});
                    cavity->setAmplitudem(1);
                    cavity->setPhasem(0.1 * (2 * cell + index));
                    steering.enter("CAV", index, true);
                    steering.bindElement(cavity);
                    steering.leave();
                    cavities.push_back(cavity);
                }
                steering.leave();
            }
        }
    };
}

// A group covers four different starting phases. Opening it leaves all four intact.
TEST(RFSteering, PreservesMixedGroupUntilApplied) {
    Lattice l;
    auto labels = l.steering.configure({"CELL::CAV->LAG", "CELL[2]::CAV[1]->VOLT"}, l.registry);
    EXPECT_EQ(l.registry.size(), 3u);
    for (const auto& name : {"CELL[1]::CAV[1]", "CELL[1]::CAV[2]", "CELL[2]::CAV[1]", "CELL[2]::CAV[2]"})
        EXPECT_NE(labels.at("RF1Apply").documentation.find(name), std::string::npos);
    l.steering.apply(2);
    EXPECT_FALSE(l.steering.hasEdits());
    for (size_t i = 0; i < l.cavities.size(); ++i)
        EXPECT_DOUBLE_EQ(l.cavities[i]->getPhasem(), 0.1 * (3 + i));
}

// Occurrence ownership detects overlap in both declaration orders and permits disjoint groups.
TEST(RFSteering, DetectsOverlapsAfterExpansion) {
    const std::string group = "CELL::CAV[1]->LAG", individual = "CELL[2]::CAV[1]->LAG";
    for (auto selectors : {std::vector{group, individual}, std::vector{individual, group},
                           std::vector{group, std::string("CELL[2]::CAV[*]->LAG")}}) {
        Lattice l;
        try {
            l.steering.configure(selectors, l.registry);
            FAIL() << "Overlapping targets accepted";
        } catch (const OpalException& e) {
            EXPECT_EQ(l.registry.size(), 0u);
            for (const auto& token : {selectors[0], selectors[1], individual})
                EXPECT_NE(e.what().find(token), std::string::npos);
        }
    }
    Lattice l;
    EXPECT_NO_THROW(l.steering.configure({group, "CELL::CAV[2]->LAG"}, l.registry));
}

// Omitted indices and [*] expand within each named parent. Two independently rebuilt
// track lines must produce the same ownership even if their cavity pointers differ.
TEST(RFSteering, MatchesIndicesWithinTheirParent) {
    for (const auto& [selector, expected] : std::map<std::string, std::vector<size_t>>{
            {"CELL[2]::CAV->LAG", {2, 3}}, {"CELL[*]::CAV[1]->LAG", {0, 2}},
            {"CELL::CAV[*]->LAG", {0, 1, 2, 3}}}) {
        Lattice l;
        const auto labels = l.steering.configure({selector}, l.registry);
        const auto& members = labels.at("RF1Apply").documentation;
        for (size_t i = 0; i < 4; ++i) {
            const auto path = std::format("CELL[{}]::CAV[{}]", 1 + i / 2, 1 + i % 2);
            EXPECT_EQ(members.find(path) != members.npos, std::ranges::find(expected, i) != expected.end());
        }
    }
}

// An unqualified repeated name, absent target, unsupported attribute or bad index is diagnosed.
TEST(RFSteering, RejectsInvalidSelections) {
    for (const auto* selector : {"CAV->LAG", "MISSING->VOLT", "CELL::CAV->FREQ",
                                 "CELL[0]::CAV->VOLT", "CELL[2]::CAV[1.1]->LAG"}) {
        Lattice l;
        EXPECT_THROW(l.steering.configure({selector}, l.registry), OpalException);
    }
}

// A single unsupported member invalidates a group before any scalar is registered.
TEST(RFSteering, RejectsGroupsWithUnsupportedCavities) {
    for (const bool timeDependent : {false, true}) {
        Lattice l;
        if (timeDependent) l.cavities.back()->setPhaseModelName("RAMP");
        else l.cavities.back()->setCavityType("SINGLEGAP");
        EXPECT_THROW(l.steering.configure({"CELL::CAV->VOLT"}, l.registry), OpalException);
        EXPECT_EQ(l.registry.size(), 0u);
    }
}

// Rank-local start values would give different GUI defaults. All ranks must reject the registry.
TEST(RFSteering, RejectsInconsistentMPISettings) {
    if (ippl::Comm->size() < 2) GTEST_SKIP() << "Requires at least two ranks";
    Lattice l;
    if (ippl::Comm->rank() == 1) l.cavities.back()->setAmplitudem(2.5);
    EXPECT_THROW(l.steering.configure({"CELL::CAV->VOLT"}, l.registry), OpalException);
    EXPECT_EQ(l.registry.size(), 0u);
}

// A real ParaView implementation can drive this without a desktop. Every MPI rank checks
// the same four physical cavities, including the IDEAL electric field after a rejected batch.
TEST(RFSteering, AppliesParaViewEditsToTrackedCavityFields) {
    const char* impl = std::getenv("CATALYST_IMPLEMENTATION_NAME");
    if (!impl || std::string_view(impl) != "paraview")
        GTEST_SKIP() << "Requires CATALYST_IMPLEMENTATION_NAME=paraview and a loadable ParaView backend";

    Lattice lattice;
    auto registry = ippl::MakeVisRegistryRuntimePtr();
    ippl::CatalystAdaptor::Pipeline pipeline;
    pipeline.script = OPALX_RF_TEST_SCRIPT;
    int runId = getpid();
    MPI_Bcast(&runId, 1, MPI_INT, 0, ippl::Comm->getCommunicator());
    pipeline.outputDirectory = std::filesystem::absolute("TestRFSteering-" + std::to_string(runId));
    const auto output = pipeline.outputDirectory;
    pipeline.live = pipeline.steer = true;
    pipeline.steeringLabels = lattice.steering.configure(
        {"CELL[*]::CAV->LAG", "CELL[2]::CAV[1]->VOLT"}, *registry);
    ippl::CatalystAdaptor adaptor(std::move(pipeline));
    adaptor.Initialize(registry);
    for (int step = 1; step <= 6; ++step) {
        adaptor.Execute(step, double(step));
        lattice.steering.apply(step + 1);
        EXPECT_EQ(lattice.steering.hasEdits(), step >= 3);
        for (size_t i = 0; i < lattice.cavities.size(); ++i) {
            const double phase = step < 3 ? 0.1 * (3 + i) : (step == 3 ? 0.1 * 3 : 0.4);
            const double amplitude = step >= 4 && i == 2 ? 2.5 : 1.0;
            auto& cavity = *lattice.cavities[i];
            EXPECT_DOUBLE_EQ(cavity.getPhasem(), phase);
            EXPECT_DOUBLE_EQ(cavity.getAmplitudem(), amplitude);
            Vector_t<double, 3> e(0), b(0);
            cavity.apply({0, 0, 0.1}, {0, 0, 0}, 0, e, b);
            EXPECT_NEAR(e[2], amplitude * 1e6 * std::cos(phase), 1e-8);
        }
    }
    adaptor.Finalize();
    if (ippl::Comm->rank() == 0) std::filesystem::remove_all(output);
}

int main(int argc, char** argv) {
    ::testing::InitGoogleTest(&argc, argv);
    ippl::initialize(argc, argv);
    const int status = RUN_ALL_TESTS();
    ippl::finalize();
    return status;
}
