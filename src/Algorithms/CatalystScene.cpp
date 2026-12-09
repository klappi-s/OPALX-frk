#include "Algorithms/CatalystScene.h"

#include "AbstractObjects/OpalData.h"
#include "BasicActions/OpalCatalyst.h"
#include "Utilities/OpalException.h"
#include "Utilities/Util.h"

#include <cerrno>
#include <filesystem>
#include <stdexcept>
#include <string_view>
#include <spawn.h>
#include <sys/wait.h>

extern char** environ;

namespace fs = std::filesystem;

namespace {
    fs::path resourceDirectory() {
        const auto installed = fs::path(Util::executablePath()).parent_path()
                             / OPALX_CATALYST_RELATIVE_DIR;
        if (fs::is_regular_file(installed / "prepare_geometry.py")) return installed;
        return OPALX_CATALYST_BUILD_DIR;
    }

    // Use argv so paths containing spaces and shell metacharacters remain literal paths.
    void runPython(std::vector<std::string> arguments, const std::string& operation) {
        std::vector<char*> argv;
        for (auto& arg : arguments) argv.push_back(arg.data());
        argv.push_back(nullptr);
        pid_t pid;
        int status = 0;
        // The embedded ParaView runtime may preload its own libpython. These helpers
        // use the interpreter on PATH, which can have a different Python ABI.
        std::vector<char*> env;
        for (auto entry = environ; *entry; ++entry) {
            if (!std::string_view(*entry).starts_with("LD_PRELOAD=")) env.push_back(*entry);
        }
        env.push_back(nullptr);
        const int error = posix_spawnp(&pid, argv.front(), nullptr, nullptr, argv.data(), env.data());
        if (error) throw std::runtime_error("Cannot launch python3 for " + operation + ".");
        while (waitpid(pid, &status, 0) < 0) {
            if (errno != EINTR) throw std::runtime_error("Cannot wait for " + operation + ".");
        }
        if (!WIFEXITED(status) || WEXITSTATUS(status) != 0)
            throw std::runtime_error(operation + " failed for " + arguments.back()
                                     + ". See the Python diagnostic above.");
    }
}

// Report the first failing rank's message to every participant before entering Catalyst.
void opalx::checkCatalystSetup(std::string message) {
    const auto comm = ippl::Comm->getCommunicator();
    const int rank = ippl::Comm->rank();
    int failed = message.empty() ? ippl::Comm->size() : rank;
    MPI_Allreduce(MPI_IN_PLACE, &failed, 1, MPI_INT, MPI_MIN, comm);
    if (failed == ippl::Comm->size()) return;
    int length = static_cast<int>(message.size());
    MPI_Bcast(&length, 1, MPI_INT, failed, comm);
    message.resize(length);
    MPI_Bcast(message.data(), length, MPI_CHAR, failed, comm);
    throw OpalException("CATALYST", message);
}

opalx::CatalystScene opalx::prepareCatalystScene(bool geometryDescriptionWritten, bool hasSelfField) {
    const auto& settings = OpalCatalyst::settings();
    auto* opal = OpalData::getInstance();
    CatalystScene scene;
    std::string error;
    fs::path geometry;
    try {
        const auto resources = resourceDirectory();
        const auto inputDir = fs::absolute(opal->getInputFn()).parent_path();
        auto folder = inputDir / settings.pipeline;
        if (!settings.pipeline.has_parent_path() && !fs::exists(folder))
            folder = resources / "profiles" / settings.pipeline;
        auto& pipeline = scene.pipeline;
        pipeline.script = folder / "pipeline.py";
        if (!fs::is_regular_file(pipeline.script))
            throw std::runtime_error("Missing pipeline entry point: " + pipeline.script.string());
        scene.needsSelfField = fs::is_regular_file(folder / "requires-self-field");
        if (scene.needsSelfField && !hasSelfField) {
            throw OpalException("CATALYST", "The selected style needs E_self from an active Cartesian PIC3D solver. "
                                            "Use PIPELINE=\"particles\" for tracking without space charge.");
        }
        pipeline.outputDirectory = fs::absolute(opal->getAuxiliaryOutputDirectory()) / "catalyst";
        pipeline.live = settings.live;
        pipeline.png = settings.png;
        pipeline.arguments = {"--extract-every", std::to_string(settings.extractEvery)};
        settings.appendCameraArguments(pipeline.arguments);
        const auto custom = std::get_if<fs::path>(&settings.geometry);
        const bool generate = !custom && std::get<bool>(settings.geometry);
        if (custom) geometry = inputDir / *custom;
        if (generate) {
            auto name = fs::path(opal->getInputBasename()).filename().string();
            geometry = pipeline.outputDirectory / (name + "_ElementPositions.vtm");
        }

        if (ippl::Comm->rank() == 0) {
            if (settings.png) fs::create_directories(pipeline.outputDirectory / "png_extracts");
            if (generate) {
                auto description = fs::absolute(opal->getAuxiliaryOutputDirectory())
                                 / (fs::path(opal->getInputBasename()).filename().string() + "_ElementPositions.json");
                if (!geometryDescriptionWritten)
                    throw std::runtime_error("The current run did not write " + description.string());
                fs::create_directories(pipeline.outputDirectory);
                runPython({"python3", (resources / "prepare_geometry.py").string(),
                           "--from-json", description.string(), geometry.string()}, "Geometry preparation");
            } else if (custom) {
                runPython({"python3", (resources / "prepare_geometry.py").string(), geometry.string()},
                          "Geometry validation");
            }
        }
    } catch (const OpalException& e) {
        error = e.what();
    } catch (const std::exception& e) {
        error = e.what();
    }
    opalx::checkCatalystSetup(error);
    if (!geometry.empty()) {
        std::error_code ec;
        opalx::checkCatalystSetup(fs::is_regular_file(geometry, ec) ? "" : "Cannot read geometry: " + geometry.string());
        scene.pipeline.arguments.insert(scene.pipeline.arguments.end(), {"--geometry", geometry.string()});
    }
    return scene;
}
