// Check deck-controlled Catalyst settings through OPALX's real command parser.
#include <gtest/gtest.h>
#include <memory>
#include <sstream>

#include "AbstractObjects/OpalData.h"
#include "BasicActions/OpalCatalyst.h"
#include "Ippl.h"
#include "OpalParser/OpalParser.h"
#include "OpalParser/Statement.h"
#include "OpalParser/StringStream.h"
#include "Utilities/OpalException.h"

extern Inform* gmsg;

namespace {
    class CatalystDeckTest : public ::testing::Test {
    protected:
        void SetUp() override {
            gmsg = new Inform("", output_m, INFORM_ALL_NODES);
            OpalData::getInstance()->addKeyword<OpalCatalyst>();
            OpalData::getInstance()->addKeyword<OpalCatalystPng>();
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
}  // namespace

#ifndef IPPL_ENABLE_CATALYST
// Builds without Catalyst may parse visualization settings but must reject activation.
TEST_F(CatalystDeckTest, DisabledBuildRejectsActivation) {
    OpalCatalyst::setEnabled(false);
    EXPECT_THROW(OpalCatalyst::setEnabled(true), OpalException);
    EXPECT_FALSE(OpalCatalyst::settings().enabled.value());
}
#endif

// The master switch alone and PNG-only commands must leave the Live viewer off.
TEST_F(CatalystDeckTest, OutputsAreOptIn) {
    const auto& config = OpalCatalyst::settings();
    EXPECT_EQ(config.liveMode, "OFF");
    EXPECT_FALSE(config.liveEnabled());
    EXPECT_FALSE(config.png);
#ifdef IPPL_ENABLE_CATALYST
    OpalCatalyst::setEnabled(true);
    EXPECT_FALSE(config.liveEnabled());
    EXPECT_FALSE(config.png);
#endif
    run("CATALYST, PNG=TRUE;");
    EXPECT_TRUE(config.png);
    EXPECT_FALSE(config.liveEnabled());
    run("CATALYST, PNG={};");
    EXPECT_FALSE(config.png);
    EXPECT_FALSE(config.liveEnabled());
}

// Only an explicit mode change replaces the viewer. OFF preserves the PNG selection and cadence.
TEST_F(CatalystDeckTest, ReplacesLiveModeIndependentlyOfPng) {
    const auto& config = OpalCatalyst::settings();
    run(R"(CATALYST, LIVE_MODE="MANUAL";)");
    EXPECT_EQ(config.liveMode, "MANUAL");
    EXPECT_TRUE(config.liveEnabled());
    EXPECT_FALSE(config.png);
    run(R"(CATALYST, LIVE_MODE="DESKTOP"; CATALYST, PNG=TRUE, EXTRACT_EVERY=3;)");
    EXPECT_EQ(config.liveMode, "DESKTOP");
    EXPECT_TRUE(config.liveEnabled());
    run(R"(CATALYST, LIVE_MODE="off"; CATALYST, LIVE_EVERY=5;)");
    EXPECT_EQ(config.liveMode, "OFF");
    EXPECT_FALSE(config.liveEnabled());
    EXPECT_TRUE(config.png);
    EXPECT_TRUE(config.pngDue(3));
    EXPECT_FALSE(config.pngDue(5));
    run(R"(CATALYST, LIVE_MODE="TRAME";)");
    EXPECT_TRUE(config.liveEnabled());
    EXPECT_EQ(config.liveMode, "TRAME");
    EXPECT_EQ(config.liveEvery, 5);
    EXPECT_TRUE(config.png);
}

// Reject removed switches and unknown modes without changing the current configuration.
// Parse each statement directly because the top-level run loop aborts MPI on a syntax error.
TEST_F(CatalystDeckTest, RejectsLegacySwitchesAndInvalidModes) {
    run(R"(CATALYST, LIVE_MODE="MANUAL";)");
    for (const auto* line :
         {"CATALYST, LIVE=TRUE;", "CATALYST, PARAVIEW_AUTOSTART=TRUE;",
          R"(CATALYST, LIVE_MODE="UNKNOWN";)"}) {
        StringStream input(line);
        std::unique_ptr<Statement> statement(parser_m.readStatement(&input));
        ASSERT_TRUE(statement);
        EXPECT_THROW(parser_m.parse(*statement), OpalException) << line;
        EXPECT_EQ(OpalCatalyst::settings().liveMode, "MANUAL");
    }
}

// Omitted settings keep their defaults. Repeated commands only update specified values.
TEST_F(CatalystDeckTest, RetainsOutputSettings) {
    EXPECT_FALSE(OpalCatalyst::settings().enabled.has_value());
    run("CATALYST, PNG=TRUE, GEOMETRY=TRUE; CATALYST, EXTRACT_EVERY=3;");
    const auto& config = OpalCatalyst::settings();
    EXPECT_EQ(config.enabled, false);
    EXPECT_FALSE(config.liveEnabled());
    EXPECT_TRUE(config.png);
    EXPECT_TRUE(std::get<bool>(config.geometry));
    EXPECT_EQ(config.extractEvery, 3);
}

// A pause choice survives subsequent commands. Unknown choices fail during parsing.
TEST_F(CatalystDeckTest, SelectsInitialPause) {
    EXPECT_TRUE(OpalCatalyst::settings().pauseAt.empty());
    run(R"(CATALYST, LIVE_MODE="TRAME", PAUSE_AT="start";)");
    EXPECT_EQ(OpalCatalyst::settings().pauseAt, "START");
    run(R"(CATALYST, PAUSE_AT="after_emission"; CATALYST, LIVE_EVERY=7;)");
    EXPECT_EQ(OpalCatalyst::settings().pauseAt, "AFTER_EMISSION");
    run(R"(CATALYST, PAUSE_AT="NEVER";)");
    EXPECT_EQ(OpalCatalyst::settings().pauseAt, "NEVER");
    EXPECT_THROW(run(R"(CATALYST, PAUSE_AT="BAD";)"), OpalException);
}

// Hosted modes accept case-insensitive names and validate the port and wait time.
TEST_F(CatalystDeckTest, ConfiguresHostedLive) {
    run(R"(CATALYST, LIVE_MODE="trame", SERVICE_PORT=8080, WAIT_FOR_CLIENT=15;)");
    EXPECT_EQ(OpalCatalyst::settings().liveMode, "TRAME");
    EXPECT_TRUE(OpalCatalyst::settings().liveEnabled());
    EXPECT_EQ(OpalCatalyst::settings().servicePort, 8080);
    EXPECT_EQ(OpalCatalyst::settings().waitForClient, 15);
    EXPECT_THROW(run("CATALYST, SERVICE_PORT=65536;"), OpalException);
    EXPECT_THROW(run("CATALYST, WAIT_FOR_CLIENT=-1;"), OpalException);
    run(R"(CATALYST, LIVE_MODE="PVSERVER";)");
    EXPECT_EQ(OpalCatalyst::settings().liveMode, "PVSERVER");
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
    EXPECT_EQ(
            columnNames(), (std::vector<std::string_view>{
                                   "energy", "dE", "emit_x", "rms_x", "emit_y", "rms_y", "emit_s",
                                   "rms_s", "charge", "numParticles"}));
    run(R"(CATALYST, DIAGNOSTICS={"EMIT_S","ENERGY","emit_s","emit_x","emit_y","mean_y","mean_x","DE"}, DIAGNOSTICS_EVERY=3;)");
    EXPECT_EQ(
            columnNames(),
            (std::vector<std::string_view>{
                    "emit_s", "energy", "emit_x", "emit_y", "mean_y", "mean_x", "dE"}));
    EXPECT_EQ(OpalCatalyst::settings().diagnosticsEvery, 3);
    EXPECT_THROW(run(R"(CATALYST, DIAGNOSTICS={"unknown"};)"), OpalException);
    EXPECT_THROW(run("CATALYST, DIAGNOSTICS_EVERY=1.5;"), OpalException);
    run("CATALYST, DIAGNOSTICS={};");
    EXPECT_TRUE(OpalCatalyst::settings().diagnostics.empty());
}

// Omission selects automatic generation. A later command must preserve an explicit opt-out.
TEST_F(CatalystDeckTest, GeometryDefaultsToAutomatic) {
    run(R"(CATALYST, VISUAL_PRESET="default";)");
    EXPECT_TRUE(std::holds_alternative<std::monostate>(OpalCatalyst::settings().geometry));
    run("CATALYST, GEOMETRY=FALSE; CATALYST, PNG=TRUE;");
    EXPECT_FALSE(std::get<bool>(OpalCatalyst::settings().geometry));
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
    run(R"(CATALYST, CAMERA_FIT={"scene","AUTO"}, ZOOM=2;)");
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_EQ(args, (std::vector<std::string>{"--camera-fit", "SCENE", "AUTO", "--zoom", "2"}));
    run(R"(CATALYST, ZOOM={0.25,1.5};)");
    args.clear();
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_EQ(
            args,
            (std::vector<std::string>{"--camera-fit", "SCENE", "AUTO", "--zoom", "0.25", "1.5"}));
    run(R"(CATALYST, CAMERA_FIT="AUTO", ZOOM=1;)");
    args.clear();
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_TRUE(args.empty());
}

// Signed angles retain their order across commands. A shared pair is forwarded only once.
TEST_F(CatalystDeckTest, ForwardsCameraAngles) {
    run(R"(CATALYST, CAMERA_ANGLE={37,12,180,-90}; CATALYST, CAMERA_FIT={"SCENE","AUTO"};)");
    std::vector<std::string> args;
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_EQ(
            args, (std::vector<std::string>{
                          "--camera-fit", "SCENE", "AUTO", "--camera-angle=37,12",
                          "--camera-angle=180,-90"}));
    run("CATALYST, CAMERA_ANGLE={-20,90};");
    args.clear();
    OpalCatalyst::settings().appendCameraArguments(args);
    EXPECT_EQ(
            args,
            (std::vector<std::string>{"--camera-fit", "SCENE", "AUTO", "--camera-angle=-20,90"}));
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

// Invalid modes and nonpositive zooms are rejected. List lengths are checked after all deck
// settings resolve.
TEST_F(CatalystDeckTest, RejectsInvalidCameras) {
    EXPECT_THROW(run(R"(CATALYST, CAMERA_FIT="OTHER";)"), OpalException);
    EXPECT_THROW(run("CATALYST, ZOOM=0;"), OpalException);
    EXPECT_THROW(run("CATALYST, ZOOM={1,-1};"), OpalException);
    run("CATALYST, ZOOM={1,2};");
    std::vector<std::string> args;
    EXPECT_THROW(OpalCatalyst::settings().appendCameraArguments(args), OpalException);
    run(R"(CATALYST, CAMERA_FIT={"AUTO","SCENE"};)");
    EXPECT_NO_THROW(OpalCatalyst::settings().appendCameraArguments(args));
}

// Steering entries survive unrelated CATALYST commands, normalize case, and clear with {}.
TEST_F(CatalystDeckTest, ReplacesAndClearsSteeringSelectors) {
    run(R"(CATALYST, STEER={"cell::cav->lag","CELL[2]::CAV[*]->VOLT"};)");
    run("CATALYST, PNG=FALSE;");
    EXPECT_EQ(
            OpalCatalyst::settings().steer,
            (std::vector<std::string>{"CELL::CAV->LAG", "CELL[2]::CAV[*]->VOLT"}));
    run(R"(CATALYST, STEER={"GUN->VOLT"};)");
    EXPECT_EQ(OpalCatalyst::settings().steer, (std::vector<std::string>{"GUN->VOLT"}));
    EXPECT_THROW(run(R"(CATALYST, STEER={"GUN->VOLT",};)"), OpalException);
    run("CATALYST, STEER={};");
    EXPECT_TRUE(OpalCatalyst::settings().steer.empty());
}

// Named panels and row counts preserve deck order. Legacy STYLE selects the same fit as AUTO.
TEST_F(CatalystDeckTest, ForwardsPanelRows) {
    run(R"(A: CATALYST_PNG, CAMERA_FIT={"style","beam","SCENE"}, LAYOUT={2,1};)"
        R"(CATALYST, PNG={A}, CAMERA_FIT="BEAM";)");
    const auto& config = OpalCatalyst::settings();
    EXPECT_EQ(config.cameraFits, (std::vector<std::string>{"BEAM"}));
    ASSERT_EQ(config.pngOutputs.size(), 1u);
    EXPECT_EQ(
            config.pngOutputs[0].options,
            (std::vector<std::string>{
                    "fit=AUTO", "fit=BEAM", "fit=SCENE", "layout=2", "layout=1"}));
}

// Invalid local fits and fractional or nonpositive row counts must fail before rendering.
TEST_F(CatalystDeckTest, RejectsInvalidPanels) {
    run(R"(A: CATALYST_PNG, CAMERA_FIT="OTHER";)");
    EXPECT_THROW(run("CATALYST, PNG={A};"), OpalException);
    run("B: CATALYST_PNG, LAYOUT={1,0}; C: CATALYST_PNG, LAYOUT={-1}; D: CATALYST_PNG, "
        "LAYOUT={1.5};");
    for (const auto& name : {"B", "C", "D"}) {
        EXPECT_THROW(run(std::string("CATALYST, PNG={") + name + "};"), OpalException);
    }
}

// The default directory is optional. Explicit paths preserve case and spaces across
// commands and can be replaced with an absolute path.
TEST_F(CatalystDeckTest, CustomVisualizationDirectory) {
    EXPECT_TRUE(OpalCatalyst::settings().customVizDir.empty());
    run(R"(CATALYST, CUSTOM_VIZ_DIR="../Shared Views"; CATALYST, PNG=TRUE;)");
    EXPECT_EQ(OpalCatalyst::settings().customVizDir, "../Shared Views");
    run(R"(CATALYST, CUSTOM_VIZ_DIR="/tmp/OPALX-views";)");
    EXPECT_EQ(OpalCatalyst::settings().customVizDir, "/tmp/OPALX-views");
}

// All three style names select layers on one PNG. Older decks must resolve to
// the same options, including explicit OFF, without changing the preset schema.
TEST_F(CatalystDeckTest, ResolvesLayerStyles) {
    run(R"(A: CATALYST_PNG, PARTICLE_STYLE="gaussian-by-e-magnitude",)"
        R"(FIELD_STYLE="glyphs-electric-vector", GEOMETRY_STYLE="OFF";)"
        R"(B: CATALYST_PNG, PARTICLES="gaussian-by-e-magnitude",)"
        R"(FIELDS="glyphs-electric-vector", GEOMETRY_STYLE="OFF";)"
        R"(CATALYST, PNG={A,B};)");
    const auto& outputs = OpalCatalyst::settings().pngOutputs;
    ASSERT_EQ(outputs.size(), 2u);
    EXPECT_EQ(
            outputs[0].options, (std::vector<std::string>{
                                        "particles=gaussian-by-e-magnitude",
                                        "fields=glyphs-electric-vector", "geometry=OFF"}));
    EXPECT_EQ(outputs[1].options, outputs[0].options);
}

// Named PNG sequences share the global step but can override the interval independently.
TEST_F(CatalystDeckTest, NamedImages) {
    run(R"(A: CATALYST_PNG, VISUAL_PRESET="default";)"
        R"(B: CATALYST_PNG, PARTICLE_STYLE="yellow-points", EXTRACT_EVERY=3;)"
        R"(CATALYST, PNG={A,B}, LIVE_MODE="TRAME", EXTRACT_EVERY=2;)"
        R"(CATALYST, TRAME_FEATURES="simple";)");
    const auto& config = OpalCatalyst::settings();
    ASSERT_EQ(config.pngOutputs.size(), 2u);
    EXPECT_TRUE(config.pngDue(2));
    EXPECT_TRUE(config.pngDue(3));
    EXPECT_FALSE(config.pngDue(5));
    EXPECT_EQ(config.trameFeatures, "simple");
    run("CATALYST, PNG={};");
    EXPECT_FALSE(config.png);
    EXPECT_TRUE(config.liveEnabled());
    EXPECT_TRUE(config.pngOutputs.empty());
    run("CATALYST, PNG={B};");
    EXPECT_FALSE(config.pngDue(2));
    run("CATALYST, PNG=FALSE;");
    EXPECT_TRUE(config.pngOutputs.empty());
    run("CATALYST, PNG=(1 < 2);");
    EXPECT_TRUE(config.pngDue(2));
}

// A missing name, non-PNG object or duplicate must fail before opening any output file.
TEST_F(CatalystDeckTest, InvalidOutputSelection) {
    run("A: CATALYST_PNG;");
    EXPECT_THROW(run("CATALYST, PNG={A,A};"), OpalException);
    EXPECT_THROW(run("CATALYST, PNG={UNKNOWN};"), OpalException);
    EXPECT_THROW(run("CATALYST, PNG={CATALYST};"), OpalException);
}

// Switching the Live clock leaves both PNG cadence and diagnostic sampling unchanged.
TEST_F(CatalystDeckTest, IndependentLiveCadence) {
    run("CATALYST, LIVE_EVERY=5, EXTRACT_EVERY=7, DIAGNOSTICS_EVERY=11;");
    const auto& config = OpalCatalyst::settings();
    EXPECT_EQ(config.liveEvery, 5);
    run("CATALYST, LIVE_INTERVAL_PS=0.5;");
    EXPECT_EQ(config.liveEvery, 1);
    EXPECT_DOUBLE_EQ(config.liveIntervalPs, .5);
    EXPECT_EQ(config.extractEvery, 7);
    EXPECT_EQ(config.diagnosticsEvery, 11);
    run("CATALYST, LIVE_EVERY=8;");
    EXPECT_DOUBLE_EQ(config.liveIntervalPs, 0.);
    EXPECT_THROW(run("CATALYST, LIVE_EVERY=1, LIVE_INTERVAL_PS=2;"), OpalException);
    EXPECT_THROW(run("CATALYST, LIVE_EVERY=0.5;"), OpalException);
    EXPECT_THROW(run("CATALYST, LIVE_INTERVAL_PS=0;"), OpalException);
}

int main(int argc, char** argv) {
    ::testing::InitGoogleTest(&argc, argv);
    ippl::initialize(argc, argv);
    const int result = RUN_ALL_TESTS();
    ippl::finalize();
    return result;
}
