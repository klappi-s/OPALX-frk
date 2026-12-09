// Check magnetic Live parameters in deck units against independently set tracking fields.
// Each MPI rank owns its own tracked occurrence and runs the same field checks.
#include <gtest/gtest.h>
#include <unistd.h>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include "Algorithms/ElementSteering.h"
#include "BeamlineCore/FieldmapElementRep.h"
#include "BeamlineCore/MultipoleRep.h"
#include "BeamlineCore/RBendRep.h"
#include "BeamlineCore/SBendRep.h"
#include "BeamlineCore/SolenoidRep.h"
#include "Fields/Fieldmap.h"
#include "Stream/InSitu/CatalystAdaptor.h"
#include "Stream/Registry/VisRegistryRuntime.h"
#include "Utilities/OpalException.h"

extern Inform* gmsg;

namespace {
    // Non-unit P0/c distinguishes normalized inputs from physical field coefficients.
    constexpr double MOMENTUM_SCALE = 2.0;
    using Vector                    = Vector_t<double, 3>;

    class MagnetSteering : public ::testing::Test {
    protected:
        static void SetUpTestSuite() {
            int argc    = 0;
            char** argv = nullptr;
            ippl::initialize(argc, argv);
            gmsg = new Inform(nullptr, -1);
        }

        static void TearDownTestSuite() {
            delete gmsg;
            gmsg = nullptr;
            ippl::finalize();
        }
    };

    opalx::SteeringParameter parameter(ElementBase& element, const std::string& attr) {
        return opalx::bindSteeringParameter(
                element, attr, element.getName() + "->" + attr, MOMENTUM_SCALE);
    }

    void expectSameField(ElementBase& actual, ElementBase& expected) {
        for (const auto& r :
             {Vector(0, 0, 0.08), Vector(-0.02, 0.01, 0.1), Vector(0.03, -0.04, 0.13)}) {
            Vector e(0), b(0), expectedE(0), expectedB(0);
            actual.apply(r, Vector(0), 0, e, b);
            expected.apply(r, Vector(0), 0, expectedE, expectedB);
            for (int d = 0; d < 3; ++d) {
                EXPECT_DOUBLE_EQ(b[d], expectedB[d]);
                EXPECT_DOUBLE_EQ(e[d], expectedE[d]);
            }
        }
    }

    template <class Bend>
    void checkBend() {
        Bend original("D");
        original.getGeometry().setElementLength(0.3);
        original.getGeometry().setBendAngle(0.05);
        original.setFieldComponents({0.8, 0.1, 0.75}, {0.02, 0.3, 0.25});
        Bend edited(original), expected(original);
        EXPECT_DOUBLE_EQ(parameter(edited, "K0").initial, 0.4);
        parameter(edited, "K0").assign(-0.1);
        parameter(edited, "K0S").assign(0.3);
        parameter(edited, "K1").assign(0.6);
        parameter(edited, "K1S").assign(-0.5);
        expected.setFieldComponents({-0.2, 1.2, 0.75}, {0.6, -1.0, 0.25});
        expectSameField(edited, expected);
        EXPECT_DOUBLE_EQ(edited.getFieldComponents(false)[2], 0.75);
        EXPECT_DOUBLE_EQ(edited.getFieldComponents(true)[2], 0.25);
        EXPECT_DOUBLE_EQ(
                edited.getGeometry().getBendAngle(), original.getGeometry().getBendAngle());
        EXPECT_DOUBLE_EQ(parameter(original, "K0").initial, 0.4);
        EXPECT_DOUBLE_EQ(parameter(original, "K1S").initial, 0.15);
    }

    // A fixed map per test process avoids MPI ranks racing on scratch files.
    std::string writeGrid(bool electric) {
        auto name = "steering-grid-" + std::to_string(getpid()) + (electric ? "-eb" : "-b");
        std::ofstream out(name);
        out << "param current=1. gradient=1.\ngrid X0=-100 Y0=-100 Z0=0 nX=2 nY=2 nZ=2 dX=200 "
               "dY=200 dZ=200\ndata\n";
        for (int x : {-100, 100})
            for (int y : {-100, 100})
                for (int z : {0, 200})
                    out << x << ' ' << y << ' ' << z << " 0 0 2" << (electric ? " 0.25 0 0" : "")
                        << '\n';
        return name;
    }
}  // namespace

// Both analytic bend kinds retain pole geometry, untouched components and sibling fields.
TEST_F(MagnetSteering, AnalyticBendEditsAreIsolatedAndCompose) {
    checkBend<SBendRep>();
    checkBend<RBendRep>();
}

// The wrapper retains its input family through cloning. Errors survive an edit to an
// existing term and a zero or missing high-order coefficient can be turned on independently.
TEST_F(MagnetSteering, MultipolesMatchStaticNormalAndSkewFieldsThroughDecapole) {
    for (auto family : {MultipoleRep::Family::Quadrupole, MultipoleRep::Family::Multipole}) {
        MultipoleRep original("M", family);
        original.getGeometry().setElementLength(0.2);
        original.setSkewComponent(1, 0.5, 0.125);
        original.setNormalComponent(1, -0.125, 0.25);
        MultipoleRep edited(original), expected(original);
        const int last = family == MultipoleRep::Family::Quadrupole ? 1 : 4;
        for (int n = 1; n <= last; ++n) {
            SCOPED_TRACE(n);
            const auto index  = "[" + std::to_string(n + 1) + "]";
            const auto normal = parameter(edited, last == 1 ? "K1" : "KN" + index);
            const auto skew   = parameter(edited, last == 1 ? "K1S" : "KS" + index);
            EXPECT_DOUBLE_EQ(normal.initial, n == 1 ? -0.0625 : 0);
            EXPECT_DOUBLE_EQ(skew.initial, n == 1 ? 0.25 : 0);
            normal.assign(0.5 * n);
            skew.assign(-2.0 * n);
            expected.setNormalComponent(n, n, n == 1 ? 0.25 : 0);
            expected.setSkewComponent(n, -4.0 * n, n == 1 ? 0.125 : 0);
            expectSameField(edited, expected);
        }
        EXPECT_DOUBLE_EQ(original.getSkewComponent(1), 0.625);
    }
}

// Scale independent electric and magnetic fields, and verify the solenoid particle and
// reference field conventions with a nonzero DKS. The magnetic-only map rejects ESCALE.
TEST_F(MagnetSteering, MapScalesAndSolenoidProduceTheirActualFields) {
    for (bool electric : {false, true}) {
        const auto file = writeGrid(electric);
        FieldmapElementRep map("MAP");
        map.setFieldMapFN(file);
        map.initialise(nullptr);
        map.goOnline(0);
        parameter(map, "BSCALE").assign(-0.5);
        if (electric)
            parameter(map, "ESCALE").assign(2.5);
        else
            EXPECT_THROW(parameter(map, "ESCALE"), OpalException);
        const Vector r(0.01, -0.02, 0.1);
        Vector e(0), b(0);
        map.apply(r, Vector(0), 0, e, b);
        EXPECT_NEAR(b[2], -1.0, 1.e-14);
        EXPECT_NEAR(e[0], electric ? 625000.0 : 0.0, 1.e-9);
        if (!electric) {
            SolenoidRep sol("SOL");
            sol.setFieldMapFN(file);
            sol.initialise(nullptr);
            sol.goOnline(0);
            sol.setDKS(0.125);
            parameter(sol, "KS").assign(-0.375);
            EXPECT_DOUBLE_EQ(sol.getBz(), -0.75);
            b = 0;
            sol.apply(r, Vector(0), 0, e, b);
            EXPECT_NEAR(b[2], -0.5, 1.e-14);
            b = 0;
            EXPECT_FALSE(sol.applyToReferenceParticle(r, Vector(0), 0, e, b));
            EXPECT_NEAR(b[2], -0.75, 1.e-14);
            sol.goOffline();
        }
        map.goOffline();
        std::filesystem::remove(file);
    }
}

// Registration rejects reserved/out-of-range orders, inapplicable element families and
// analytic coefficients on profiled bends. Overlapping group and indexed claims fail atomically.
TEST_F(MagnetSteering, RejectsIneffectiveAndOverlappingControls) {
    MultipoleRep magnet("M"), quad("Q", MultipoleRep::Family::Quadrupole);
    for (auto attr : {"KN", "KN[1]", "KS[0]", "KS[6]", "KS[*]", "KN[02]", "K1"})
        EXPECT_THROW(parameter(magnet, attr), OpalException);
    EXPECT_THROW(parameter(quad, "KS[2]"), OpalException);
    SBendRep sector("D");
    EXPECT_THROW(parameter(sector, "K2"), OpalException);
    RBendRep profile("PROFILE");
    profile.setFieldMap("1DPROFILE1-DEFAULT");
    EXPECT_THROW(parameter(profile, "K0"), OpalException);

    opalx::ElementSteering steering(MOMENTUM_SCALE);
    ippl::VisRegistryRuntime registry;
    for (int i = 1; i <= 2; ++i) {
        steering.enter("M", i, true);
        steering.bindElement(std::make_shared<MultipoleRep>(magnet));
        steering.leave();
    }
    EXPECT_THROW(steering.configure({"M[*]->KN[3]", "M[2]->KN[3]"}, registry), OpalException);
    EXPECT_EQ(registry.size(), 0u);
    EXPECT_NO_THROW(steering.configure({"M[*]->KN[3]", "M[2]->KS[3]"}, registry));
    EXPECT_EQ(registry.size(), 2u);
}

// Real ParaView delivers one mixed-family batch to all MPI ranks. An overflowing
// physical coefficient rejects every edit in the second batch, including the valid one.
TEST_F(MagnetSteering, ParaViewGroupAndIndexedEditsAreAtomic) {
    const char* implementation = std::getenv("CATALYST_IMPLEMENTATION_NAME");
    if (!implementation || std::string_view(implementation) != "paraview")
        GTEST_SKIP() << "Requires the ParaView Catalyst implementation";

    opalx::ElementSteering steering(MOMENTUM_SCALE);
    auto registry = ippl::MakeVisRegistryRuntimePtr();
    MultipoleRep prototype("Q", MultipoleRep::Family::Quadrupole);
    prototype.setNormalComponent(1, 0.0, 0.125);
    SBendRep bend("D");
    bend.setFieldComponents({0.25, 0.0}, {0., 0.});
    std::vector<std::shared_ptr<MultipoleRep>> quads;
    std::vector<std::shared_ptr<SBendRep>> bends;
    for (int i = 1; i <= 2; ++i) {
        steering.enter("CELL", i, false);
        steering.enter("Q", 1, true);
        quads.push_back(std::make_shared<MultipoleRep>(prototype));
        steering.bindElement(quads.back());
        steering.leave();
        steering.enter("D", 1, true);
        bends.push_back(std::make_shared<SBendRep>(bend));
        steering.bindElement(bends.back());
        steering.leave();
        steering.leave();
    }
    ippl::CatalystAdaptor::Pipeline pipeline;
    pipeline.steeringLabels = steering.configure({"CELL::Q->K1", "CELL[2]::D->K0"}, *registry);
    pipeline.script         = OPALX_MAGNET_TEST_SCRIPT;
    pipeline.live = pipeline.steer = true;
    int runId                      = getpid();
    MPI_Bcast(&runId, 1, MPI_INT, 0, ippl::Comm->getCommunicator());
    const auto output = std::filesystem::absolute("TestMagnetSteering-" + std::to_string(runId));
    pipeline.outputDirectory = output;
    ippl::CatalystAdaptor adaptor(std::move(pipeline));
    adaptor.Initialize(registry);
    for (int step = 1; step <= 4; ++step) {
        adaptor.Execute(step, double(step));
        steering.apply(step + 1);
        for (const auto& quad : quads)
            EXPECT_DOUBLE_EQ(quad->getNormalComponent(1), step == 1 ? 0.125 : -0.375);
        EXPECT_DOUBLE_EQ(bends[0]->getB(), 0.25);
        EXPECT_DOUBLE_EQ(bends[1]->getB(), step == 1 ? 0.25 : 1.5);
    }
    adaptor.Finalize();
    if (ippl::Comm->rank() == 0) std::filesystem::remove_all(output);
}
