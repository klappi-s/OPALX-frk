// Check deck-controlled Catalyst settings through OPALX's real command parser.
#include <gtest/gtest.h>
#include <sstream>

#include "AbstractObjects/OpalData.h"
#include "BasicActions/OpalCatalyst.h"
#include "Ippl.h"
#include "OpalParser/OpalParser.h"
#include "OpalParser/StringStream.h"
#include "Utilities/OpalException.h"

extern Inform* gmsg;

namespace {
    class CatalystDeckTest : public ::testing::Test {
    protected:
        void SetUp() override {
            gmsg = new Inform("", output_m, INFORM_ALL_NODES);
            OpalData::getInstance()->create(new OpalCatalyst());
        }
        void TearDown() override {
            OpalData::deleteInstance();
            delete gmsg;
            gmsg = nullptr;
        }
        void run(const std::string& input) { parser_m.run(new StringStream(input)); }
        std::ostringstream output_m;
        OpalParser parser_m;
    };
}

// Omitted settings keep their defaults. Repeated commands only update specified values.
TEST_F(CatalystDeckTest, RetainsOutputSettings) {
    EXPECT_FALSE(OpalCatalyst::settings().enabled.has_value());
    run("CATALYST, LIVE=FALSE, PNG=TRUE, GEOMETRY=TRUE; CATALYST, EXTRACT_EVERY=3;");
    const auto& config = OpalCatalyst::settings();
    EXPECT_EQ(config.enabled, false);
    EXPECT_FALSE(config.live);
    EXPECT_TRUE(config.png);
    EXPECT_TRUE(std::get<bool>(config.geometry));
    EXPECT_EQ(config.extractEvery, 3);
}

// Autostart is opt-in. Repeated commands retain it until explicitly disabled.
TEST_F(CatalystDeckTest, RetainsDesktopAutostart) {
    EXPECT_EQ(OpalCatalyst::settings().liveMode(), "MANUAL");
    run("CATALYST, PARAVIEW_AUTOSTART=TRUE; CATALYST, PNG=FALSE;");
    EXPECT_EQ(OpalCatalyst::settings().liveMode(), "DESKTOP");
    EXPECT_TRUE(OpalCatalyst::settings().live);
    run("CATALYST, PARAVIEW_AUTOSTART=FALSE;");
    EXPECT_EQ(OpalCatalyst::settings().liveMode(), "MANUAL");
}

// Hosted modes use an independent service port and validate explicit desktop aliases.
TEST_F(CatalystDeckTest, ConfiguresHostedLive) {
    run(R"(CATALYST, LIVE_MODE="trame", SERVICE_PORT=8080, WAIT_FOR_CLIENT=15;)");
    EXPECT_EQ(OpalCatalyst::settings().liveMode(), "TRAME");
    EXPECT_EQ(OpalCatalyst::settings().servicePort, 8080);
    EXPECT_EQ(OpalCatalyst::settings().waitForClient, 15);
    EXPECT_THROW(run("CATALYST, PARAVIEW_AUTOSTART=TRUE;"), OpalException);
    EXPECT_THROW(run("CATALYST, SERVICE_PORT=65536;"), OpalException);
    EXPECT_THROW(run("CATALYST, WAIT_FOR_CLIENT=-1;"), OpalException);
    EXPECT_THROW(run(R"(CATALYST, LIVE_MODE="UNKNOWN";)"), OpalException);
    run(R"(CATALYST, LIVE_MODE="PVSERVER";)");
    EXPECT_EQ(OpalCatalyst::settings().liveMode(), "PVSERVER");
}

// The ten default diagnostics follow the browser order. Explicit lists accept the native
// statistics names, preserve order, ignore duplicates and reject unsupported names or cadence.
TEST_F(CatalystDeckTest, ConfiguresBrowserDiagnostics) {
    const auto columnNames = [] {
        std::vector<std::string_view> names;
        for (auto index : OpalCatalyst::settings().diagnostics)
            names.push_back(OpalCatalyst::DIAGNOSTIC_NAMES.at(index));
        return names;
    };
    EXPECT_EQ(columnNames(), (std::vector<std::string_view>{
        "energy", "dE", "emit_x", "rms_x", "emit_y", "rms_y", "emit_s", "rms_s", "charge", "numParticles"}));
    run(R"(CATALYST, DIAGNOSTICS={"EMIT_S","ENERGY","emit_s","emit_x","emit_y","mean_y","mean_x","DE"}, DIAGNOSTICS_EVERY=3;)");
    EXPECT_EQ(columnNames(), (std::vector<std::string_view>{
        "emit_s", "energy", "emit_x", "emit_y", "mean_y", "mean_x", "dE"}));
    EXPECT_EQ(OpalCatalyst::settings().diagnosticsEvery, 3);
    EXPECT_THROW(run(R"(CATALYST, DIAGNOSTICS={"unknown"};)"), OpalException);
    EXPECT_THROW(run("CATALYST, DIAGNOSTICS_EVERY=1.5;"), OpalException);
    run("CATALYST, DIAGNOSTICS={};");
    EXPECT_TRUE(OpalCatalyst::settings().diagnostics.empty());
}

// A quoted word resembling a boolean is a case-sensitive model path.
TEST_F(CatalystDeckTest, DistinguishesPathsAndBooleans) {
    run("CATALYST, GEOMETRY=\"FALSE\", PIPELINE=\"Test Dir/My scene\";");
    EXPECT_EQ(std::get<std::filesystem::path>(OpalCatalyst::settings().geometry), "FALSE");
    EXPECT_EQ(OpalCatalyst::settings().pipeline, "Test Dir/My scene");
    run("CATALYST, GEOMETRY=FALSE;");
    EXPECT_FALSE(std::get<bool>(OpalCatalyst::settings().geometry));
}

// Invalid frequencies and unquoted model names fail before any rendering can occur.
TEST_F(CatalystDeckTest, ValidatesExtractionSettings) {
    for (const auto& interval : {"0", "-1", "1.5"}) {
        EXPECT_THROW(run(std::string("CATALYST, EXTRACT_EVERY=") + interval + ";"), OpalException);
    }
    EXPECT_THROW(run("CATALYST, GEOMETRY=MODEL;"), OpalException);
}

// Scalar settings and ordered arrays use normal OPALX syntax. A common zoom also applies to a list.
TEST_F(CatalystDeckTest, ForwardsOrderedCameraSettings) {
    std::vector<std::string> args;
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_TRUE(args.empty());
    run(R"(CATALYST, CAMERA_FIT={"scene","STYLE"}, ZOOM=2;)");
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_EQ(args, (std::vector<std::string>{"--camera-fit", "SCENE", "STYLE", "--zoom", "2"}));
    run(R"(CATALYST, ZOOM={0.25,1.5};)");
    args.clear();
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_EQ(args, (std::vector<std::string>{"--camera-fit", "SCENE", "STYLE", "--zoom", "0.25", "1.5"}));
    run(R"(CATALYST, CAMERA_FIT="STYLE", ZOOM=1;)");
    args.clear();
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_TRUE(args.empty());
}

// Signed angles retain their order across commands. A shared pair is forwarded only once.
TEST_F(CatalystDeckTest, ForwardsCameraAngles) {
    run(R"(CATALYST, CAMERA_ANGLE={37,12,180,-90}; CATALYST, CAMERA_FIT={"SCENE","STYLE"};)");
    std::vector<std::string> args;
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_EQ(args, (std::vector<std::string>{"--camera-fit", "SCENE", "STYLE",
                                              "--camera-angle=37,12", "--camera-angle=180,-90"}));
    run("CATALYST, CAMERA_ANGLE={-20,90};");
    args.clear();
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_EQ(args, (std::vector<std::string>{"--camera-fit", "SCENE", "STYLE", "--camera-angle=-20,90"}));
}

// The deck rejects incomplete pairs and out-of-range elevations. The final fit count must match.
TEST_F(CatalystDeckTest, RejectsInvalidAngles) {
    for (const auto& value : {"0", "{0,0,10}", "{0,91}", "{0,-91}"}) {
        EXPECT_THROW(run(std::string("CATALYST, CAMERA_ANGLE=") + value + ";"), OpalException);
    }
    run("CATALYST, CAMERA_ANGLE={0,90,0,-90};");
    std::vector<std::string> args;
    EXPECT_THROW(OpalCatalyst::settings().appendCameraArguments(args), OpalException);
}

// Invalid modes and nonpositive zooms are rejected. List lengths are checked after all deck settings resolve.
TEST_F(CatalystDeckTest, RejectsInvalidCameras) {
    EXPECT_THROW(run(R"(CATALYST, CAMERA_FIT="OTHER";)"), OpalException);
    EXPECT_THROW(run("CATALYST, ZOOM=0;"), OpalException);
    EXPECT_THROW(run("CATALYST, ZOOM={1,-1};"), OpalException);
    run("CATALYST, ZOOM={1,2};");
    std::vector<std::string> args;
    EXPECT_THROW(OpalCatalyst::settings().appendCameraArguments(args), OpalException);
    run(R"(CATALYST, CAMERA_FIT={"STYLE","SCENE"};)");
    EXPECT_NO_THROW(OpalCatalyst::settings().appendCameraArguments(args));
}

// Steering entries survive unrelated CATALYST commands, normalize case, and clear with {}.
TEST_F(CatalystDeckTest, ReplacesAndClearsSteeringSelectors) {
    run(R"(CATALYST, STEER={"cell::cav->lag","CELL[2]::CAV[*]->VOLT"};)");
    run("CATALYST, PNG=FALSE;");
    EXPECT_EQ(OpalCatalyst::settings().steer,
              (std::vector<std::string>{"CELL::CAV->LAG", "CELL[2]::CAV[*]->VOLT"}));
    run(R"(CATALYST, STEER={"GUN->VOLT"};)");
    EXPECT_EQ(OpalCatalyst::settings().steer, (std::vector<std::string>{"GUN->VOLT"}));
    EXPECT_THROW(run(R"(CATALYST, STEER={"GUN->VOLT",};)"), OpalException);
    run("CATALYST, STEER={};");
    EXPECT_TRUE(OpalCatalyst::settings().steer.empty());
}

int main(int argc, char** argv) {
    ::testing::InitGoogleTest(&argc, argv);
    ippl::initialize(argc, argv);
    const int result = RUN_ALL_TESTS();
    ippl::finalize();
    return result;
}
