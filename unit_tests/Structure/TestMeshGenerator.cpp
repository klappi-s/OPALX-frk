// Check that visualization preserves tracking dimensions and distinguishes magnet families.
#include <cmath>
#include <map>
#include "AbsBeamline/Box.h"
#include "AbsBeamline/FieldmapElement.h"
#include "AbsBeamline/Monitor.h"
#include "AbsBeamline/Multipole.h"
#include "AbsBeamline/SBend.h"
#include "Structure/MeshGenerator.h"
#include "gtest/gtest.h"

class MeshGeneratorTest : public ::testing::Test {
protected:
    static void SetUpTestSuite() { Kokkos::initialize(); }
    static void TearDownTestSuite() { Kokkos::finalize(); }
    static auto describe(const ElementBase& element) {
        MeshGenerator generator;
        generator.describe(element);
        return generator.descriptions_m.at(0);
    }

    static void checkBend(double horizontal, double vertical, bool finite, bool shared) {
        SBend bend("BEND");
        bend.getGeometry() = Geometry::makeSBend(1.0, 0.5);
        bend.setAperture(
                ApertureType::RECTANGULAR,
                finite ? std::vector<double>{horizontal, vertical} : std::vector<double>{1e6, 1e6});
        const auto aperture = bend.getAperture();
        MeshGenerator generator;
        if (shared) generator.setDriftReference(horizontal, vertical);
        generator.add(bend);
        ASSERT_EQ(generator.elements_m.size(), 1u);
        const auto& mesh = generator.elements_m.front();
        ASSERT_FALSE(mesh.vertices_m.empty());
        EXPECT_FALSE(mesh.triangles_m.empty());
        EXPECT_EQ(mesh.type_m, MeshGenerator::DIPOLE);
        EXPECT_DOUBLE_EQ(mesh.vertices_m.front()(0), horizontal);
        EXPECT_DOUBLE_EQ(mesh.vertices_m.front()(1), vertical);
        for (const auto& vertex : mesh.vertices_m)
            for (int d = 0; d < 3; ++d)
                EXPECT_TRUE(std::isfinite(vertex(d)));
        EXPECT_EQ(bend.getAperture(), aperture);
        EXPECT_DOUBLE_EQ(bend.getGeometry().getCurvature(), 0.5);
    }
};

// A bend without a finite aperture still receives a finite display radius.
TEST_F(MeshGeneratorTest, UnboundedApertureGetsDisplayDefault) {
    checkBend(0.05, 0.05, false, false);
}
// A supplied beamline radius replaces the fallback for an unbounded aperture.
TEST_F(MeshGeneratorTest, UnboundedApertureUsesSharedSupport) { checkBend(0.2, 0.1, false, true); }
// The generated bend keeps an explicitly supplied rectangular aperture.
TEST_F(MeshGeneratorTest, FiniteApertureKeepsItsDimensions) { checkBend(0.03, 0.02, true, false); }

// A solid jaw uses the two half-sizes of its absorbing material even without an aperture setting.
TEST_F(MeshGeneratorTest, BoxDescriptionUsesMaterialDimensions) {
    Box jaw("JAW");
    jaw.setHalfSize(0.4, 0.346);
    jaw.getGeometry().setElementLength(0.1);
    const auto desc = describe(jaw);
    EXPECT_EQ(desc.type, "BOX");
    EXPECT_EQ(desc.transverseKind, "rectangular");
    EXPECT_DOUBLE_EQ(desc.semiX, 0.4);
    EXPECT_DOUBLE_EQ(desc.semiY, 0.346);
    EXPECT_DOUBLE_EQ(desc.length, 0.1);
}

// The local origin and the start of an asymmetric shim map are distinct in the display description.
TEST_F(MeshGeneratorTest, FieldmapDescriptionPreservesStart) {
    FieldmapElement shim("SHIM");
    shim.getGeometry().setElementLength(0.73);
    shim.getGeometry().setStartZ(-1.38);
    const auto desc = describe(shim);
    EXPECT_EQ(desc.type, "FIELDMAP");
    EXPECT_DOUBLE_EQ(desc.position(2), 0.0);
    EXPECT_DOUBLE_EQ(desc.startZ, -1.38);
    EXPECT_DOUBLE_EQ(desc.length, 0.73);
}

// A single nonzero coefficient identifies the order. Adding a second order must
// suppress the pole-count symbol, even when the largest index stays the same.
TEST_F(MeshGeneratorTest, DisplayDistinguishesPureAndMixedOrders) {
    Multipole magnet("M");
    magnet.setNormalComponent(2, 1.);
    EXPECT_EQ(describe(magnet).display.at("pure_order"), 3);
    magnet.setSkewComponent(1, .2);
    const auto mixed = describe(magnet);
    EXPECT_EQ(mixed.display.at("pure_order"), 0);
    EXPECT_DOUBLE_EQ(mixed.display.at("skew_2"), magnet.getSkewComponent(1));
    EXPECT_EQ(mixed.multipoleOrder, 3);
}

// A probe uses the finite local x range of a spatial monitor and publishes both endpoints.
TEST_F(MeshGeneratorTest, MonitorWithFiniteRangeDescribesAProbe) {
    Monitor monitor("P");
    EXPECT_EQ(describe(monitor).type, "MONITOR");
    monitor.setRange(-0.2, 0.3);
    const auto probe = describe(monitor);
    EXPECT_EQ(probe.type, "PROBE");
    ASSERT_EQ(probe.designPath.size(), 2u);
    EXPECT_DOUBLE_EQ(probe.designPath.front()(0), -0.2);
    EXPECT_DOUBLE_EQ(probe.designPath.back()(0), 0.3);
}
