#ifdef IPPL_ENABLE_CATALYST
#include "Algorithms/CatalystScene.h"

#include "Utilities/OpalException.h"
#include "Utilities/Util.h"

#include "PartBunch/PartBunch.h"
#include "Physics/Units.h"

#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>
#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <format>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string_view>
#include <system_error>
#include <thread>

extern char** environ;

namespace fs = std::filesystem;

namespace {
    // CUDA device lambdas cannot capture a view of a function-local type.
    struct CatalystLoss {
        ippl::Vector<double, 3> position;
        std::int64_t id;
    };

    fs::path resourceDirectory() {
        const auto installed =
                fs::path(Util::executablePath()).parent_path() / OPALX_CATALYST_RELATIVE_DIR;
        if (fs::is_regular_file(installed / "opalx_viz/geometry/prepare_geometry.py"))
            return installed;
        return OPALX_CATALYST_BUILD_DIR;
    }

    // Use argv so paths containing spaces and shell metacharacters remain literal paths.
    pid_t spawnPython(std::vector<std::string> arguments, const std::string& operation) {
        // Read only the first link. Resolving venv/bin/python3 itself would bypass the venv.
        static const auto interpreter = [] {
            const auto link = resourceDirectory() / "python";
            std::error_code error;
            const auto path = fs::read_symlink(link, error);
            if (error)
                throw std::runtime_error(
                        "Missing Catalyst Python link " + link.string()
                        + ". Rebuild or reinstall OPALX.");
            auto executable = (link.parent_path() / path).lexically_normal().string();
            std::clog << "OPALX visualization Python: " << executable << '\n';
            return executable;
        }();
        arguments.insert(arguments.begin(), {interpreter, "-I", "-B"});
        std::vector<char*> argv;
        for (auto& arg : arguments)
            argv.push_back(arg.data());
        argv.push_back(nullptr);
        pid_t pid;
        // Keep ParaView's Python ABI and any activated shell environment out of host helpers.
        std::vector<char*> env;
        for (auto entry = environ; *entry; ++entry) {
            const std::string_view name(*entry);
            if (!name.starts_with("LD_PRELOAD=") && !name.starts_with("PYTHONHOME=")
                && !name.starts_with("PYTHONPATH="))
                env.push_back(*entry);
        }
        env.push_back(nullptr);
        const int error =
                posix_spawn(&pid, argv.front(), nullptr, nullptr, argv.data(), env.data());
        if (error)
            throw std::runtime_error(
                    "Cannot launch " + interpreter + " for " + operation + ". "
                    + std::generic_category().message(error)
                    + ". Check OPALX_VIZ_PYTHON or reinstall OPALX.");
        return pid;
    }

    void runPython(std::vector<std::string> arguments, const std::string& operation) {
        auto pid   = spawnPython(arguments, operation);
        int status = 0;
        while (waitpid(pid, &status, 0) < 0) {
            if (errno != EINTR) throw std::runtime_error("Cannot wait for " + operation + ".");
        }
        if (!WIFEXITED(status) || WEXITSTATUS(status) != 0)
            throw std::runtime_error(
                    operation + " failed for " + arguments.back()
                    + ". See the Python diagnostic above.");
    }

    // All ranks resolve the run resources before rank zero starts a Live client or service.
    std::string createLiveSession(const fs::path& outputDirectory) {
        std::string directory;
        std::string error;
        if (ippl::Comm->rank() == 0) {
            try {
                fs::create_directories(outputDirectory);
                directory = (outputDirectory / "live-XXXXXX").string();
                if (!::mkdtemp(directory.data())) {
                    throw std::runtime_error(
                            "Cannot create a ParaView Live session in " + outputDirectory.string());
                }
            } catch (const std::exception& e) {
                error = e.what();
            }
        }
        opalx::checkCatalystSetup(error);
        auto comm  = ippl::Comm->getCommunicator();
        int length = static_cast<int>(directory.size());
        MPI_Bcast(&length, 1, MPI_INT, 0, comm);
        directory.resize(length);
        MPI_Bcast(directory.data(), length, MPI_CHAR, 0, comm);
        return directory;
    }
}  // namespace

// Report the first failing rank's message to every participant before entering Catalyst.
void opalx::checkCatalystSetup(std::string message) {
    const auto comm = ippl::Comm->getCommunicator();
    const int rank  = ippl::Comm->rank();
    int failed      = message.empty() ? ippl::Comm->size() : rank;
    MPI_Allreduce(MPI_IN_PLACE, &failed, 1, MPI_INT, MPI_MIN, comm);
    if (failed == ippl::Comm->size()) return;
    int length = static_cast<int>(message.size());
    MPI_Bcast(&length, 1, MPI_INT, failed, comm);
    message.resize(length);
    MPI_Bcast(message.data(), length, MPI_CHAR, failed, comm);
    throw OpalException("CATALYST", message);
}

opalx::CatalystService::~CatalystService() {
    if (pid_m > 0) {
        kill(pid_m, SIGTERM);
        while (waitpid(pid_m, nullptr, 0) < 0 && errno == EINTR) {
        }
    }
}

void opalx::CatalystService::start(
        const std::string& directory, bool steering, const CatalystSettings& settings) {
    if (directory.empty()) return;
    std::string error;
    if (ippl::Comm->rank() == 0) {
        try {
            const auto& mode   = settings.liveMode;
            const bool desktop = mode == "DESKTOP";
            if (!settings.pauseAt.empty()) {
                std::ofstream pause(fs::path(directory) / "pause-at");
                if (!(pause << settings.pauseAt << std::endl))
                    throw std::runtime_error("Cannot write the initial Live pause setting.");
            }
            std::vector<std::string> arguments{
                    (resourceDirectory() / "opalx_viz"
                     / (desktop ? "desktop/start_desktop.py" : "live/host_service.py"))
                            .string(),
                    directory};
            if (!desktop) {
                arguments.insert(
                        arguments.end(),
                        {mode, std::to_string(settings.servicePort),
                         std::to_string(settings.waitForClient), std::to_string(getpid())});
            }
            if (steering)
                arguments.push_back(
                        (fs::path(directory).parent_path() / "catalyst_proxy.xml").string());
            if (desktop) {
                runPython(std::move(arguments), "ParaView desktop startup");
            } else {
                pid_m               = spawnPython(std::move(arguments), "hosted Catalyst service");
                const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(60)
                                      + std::chrono::seconds(settings.waitForClient);
                while (!fs::exists(fs::path(directory) / "ready")) {
                    int status = 0;
                    if (waitpid(pid_m, &status, WNOHANG) == pid_m) {
                        pid_m = -1;
                        // A single-client pvserver can close cleanly while OPALX is still
                        // waiting for the desktop to enable Catalyst Live.
                        if (mode == "PVSERVER" && WIFEXITED(status) && WEXITSTATUS(status) == 0
                            && fs::exists(fs::path(directory) / "endpoint")) {
                            std::cerr << "OPALX PVSERVER client disconnected before Catalyst Live "
                                         "started. Continuing tracking.\n";
                            break;
                        }
                        std::ifstream details(fs::path(directory) / "startup-error");
                        std::string reason;
                        std::getline(details, reason);
                        throw std::runtime_error(
                                mode + " startup failed. " + (reason.empty() ? "" : reason + " ")
                                + "See " + directory + "/service.log");
                    }
                    if (std::chrono::steady_clock::now() >= deadline)
                        throw std::runtime_error(
                                mode + " startup timed out. See " + directory + "/service.log");
                    std::this_thread::sleep_for(std::chrono::milliseconds(50));
                }
            }
        } catch (const std::exception& e) {
            error = e.what();
        }
    }
    checkCatalystSetup(error);
}

// In mixed Live/PNG runs Catalyst may already be rendering images during emission.
void opalx::signalCatalystEmissionDone(const std::string& session) {
    std::string error;
    if (ippl::Comm->rank() == 0 && !std::ofstream(fs::path(session) / "emission-done"))
        error = "Cannot signal emission completion to Catalyst.";
    checkCatalystSetup(error);
}

void opalx::recordCatalystLosses(
        const std::string& session, unsigned long long step, size_t bunch,
        ParticleContainer_t& particles) {
    const auto invalid = particles.InvalidMask.getView();
    const auto count   = particles.getLocalNum();
    size_type lost     = 0;
    Kokkos::parallel_reduce(
            "Catalyst::countLosses", count,
            KOKKOS_LAMBDA(size_type i, size_type & sum) { sum += invalid(i) ? 1 : 0; }, lost);
    std::string error;
    if (lost) {
        const auto positions = particles.R.getView();
        const auto ids       = particles.ID.getView();
        Kokkos::View<CatalystLoss*> events("Catalyst::losses", lost);
        Kokkos::parallel_scan(
                "Catalyst::packLosses", count,
                KOKKOS_LAMBDA(size_type i, size_type & offset, bool final) {
                    if (invalid(i)) {
                        if (final) {
                            events(offset).position = positions(i);
                            events(offset).id       = ids(i);
                        }
                        ++offset;
                    }
                });
        Kokkos::fence("Catalyst::packLosses");
        const auto host = Kokkos::create_mirror_view_and_copy(Kokkos::HostSpace(), events);
        const auto path =
                fs::path(session) / std::format("losses-{}-{}.csv", bunch, ippl::Comm->rank());
        std::ofstream out(path, std::ios::app);
        if (out.tellp() == 0) out << "step,id,x,y,z\n";
        out << std::setprecision(17);
        for (size_type i = 0; i < lost; ++i) {
            const auto lab = particles.getToLabTrafo().transformTo(host(i).position);
            out << step << ',' << host(i).id << ',' << lab[0] << ',' << lab[1] << ',' << lab[2]
                << '\n';
        }
        out.close();
        if (!out) error = "Cannot write particle losses to " + path.string();
    }
    checkCatalystSetup(error);
}

ippl::ParticleAttributeSelection opalx::catalystParticleAttributes(
        const ParticleContainer_t& particles) {
    // Migration scratch attributes are internal. Only publish physical particle data and IDs.
    std::vector<std::string> names{"dt", "Bin", "P", "E", "B", "InvalidMask"};
    if (particles.getQMStorageMode() == ParticleContainer_t::QMStorageMode::Attributes)
        names.insert(names.end(), {"Q", "M"});
    if (particles.hasSpin()) names.emplace_back("Pol");
    auto selection = ippl::ParticleAttributeSelection::minimal(std::move(names));
    selection.withParticleIds().withRankIds();
    return selection;
}

void opalx::CatalystDiagnostics::open(
        const std::string& session, const CatalystSettings& settings) {
    interval_m          = settings.diagnosticsEvery;
    columns_m           = settings.diagnostics;
    const auto& columns = columns_m;
    if (columns.empty()) return;
    std::string error;
    if (ippl::Comm->rank() == 0) {
        stream_m.open(fs::path(session) / "diagnostics.csv");
        if (!stream_m) error = "Cannot open browser diagnostics in " + session;
        stream_m << "step,bunch,t,s";
        for (auto i : columns)
            stream_m << ',' << CatalystSettings::DIAGNOSTIC_NAMES[i];
        stream_m << '\n' << std::setprecision(17);
        stream_m.flush();
    }
    checkCatalystSetup(error);
    enabled_m     = true;
    writeCharge_m = std::ranges::any_of(columns, [](auto i) {
        return CatalystSettings::DIAGNOSTIC_NAMES[i] == "charge";
    });
}

bool opalx::CatalystDiagnostics::due(unsigned long long step) const {
    return enabled_m && step % interval_m == 0;
}

void opalx::CatalystDiagnostics::sample(
        const PartBunch_t& bunch, unsigned long long step,
        std::span<const moments::BeamMoments> samples) {
    if (!due(step)) return;

    const bool writer = ippl::Comm->rank() == 0;
    if (!writer && !writeCharge_m) return;
    const auto& containers = bunch.getParticleContainers();
    for (size_t i = 0; i < containers.size(); ++i) {
        const auto& pc = containers[i];
        if (!pc) continue;
        const auto n = pc->getTotalNum();
        // Per-particle charges may differ. Their sum is collective even on ranks with no local
        // particles.
        const double charge = n && writeCharge_m ? pc->sumParticleCharges() : 0.0;
        if (!writer) continue;
        const auto& sample   = samples[i];
        const auto rms       = n ? sample.rmsR() : Vector_t<double, 3>(0.0);
        const auto mean      = n ? sample.meanR() : Vector_t<double, 3>(0.0);
        const auto emittance = n ? sample.normalizedEmittance() : Vector_t<double, 3>(0.0);
        const std::array values{
                n ? sample.meanKineticEnergy() : 0.0,
                n ? sample.stdKineticEnergy() : 0.0,
                emittance[0],
                rms[0],
                emittance[1],
                rms[1],
                emittance[2],
                rms[2],
                charge,
                double(n),
                mean[0],
                mean[1]};
        static_assert(values.size() == CatalystSettings::DIAGNOSTIC_NAMES.size());
        stream_m << step << ',' << i << ',' << bunch.getT() * Units::s2ns << ',' << pc->get_sPos();
        for (auto column : columns_m)
            stream_m << ',' << values[column];
        stream_m << '\n';
    }
    if (!writer) return;
    stream_m.flush();
    if (!stream_m) *ippl::Info << "Cannot write browser diagnostics. Tracking continues." << endl;
}

opalx::CatalystScene opalx::prepareCatalystScene(
        const CatalystSettings& settings, const run::RunContext& context,
        bool geometryDescriptionWritten, bool hasSelfField) {
    CatalystScene scene;
    std::string error;
    fs::path geometry, config;
    // Rank zero resolves the union of the active views once, before any conversion.
    std::array<int, 2> requirements{};  // self-field mesh, lattice
    try {
        const auto resources = resourceDirectory();
        const auto inputDir  = fs::absolute(context.inputFileName).parent_path();
        auto folder          = inputDir / settings.pipeline;
        const bool builtin =
                !settings.pipeline.has_parent_path() && !fs::exists(folder)
                && (settings.pipeline == "particles" || settings.pipeline == "field-slice"
                    || settings.pipeline == "particles-and-field-slice");
        if (settings.liveEnabled() && !settings.pauseAt.empty()
            && (!builtin || (settings.liveMode != "DESKTOP" && settings.liveMode != "TRAME")))
            throw std::runtime_error(
                    "PAUSE_AT requires a built-in DESKTOP or TRAME Live pipeline.");
        if (!builtin && !settings.customVizDir.empty())
            throw std::runtime_error("CUSTOM_VIZ_DIR requires a built-in Catalyst pipeline.");
        if (!builtin
            && (!settings.visualPreset.empty() || !settings.pngOutputs.empty()
                || (settings.liveEnabled() && settings.trameFeatures != "default")))
            throw std::runtime_error(
                    "Custom pipeline folders must manage their own presets, features and PNGs.");
        auto& pipeline  = scene.pipeline;
        pipeline.script = (builtin ? resources : folder) / "pipeline.py";
        if (!fs::is_regular_file(pipeline.script))
            throw std::runtime_error("Missing pipeline entry point: " + pipeline.script.string());
        scene.needsSelfField = !builtin && fs::is_regular_file(folder / "requires-self-field");
        if (scene.needsSelfField && !hasSelfField) {
            throw OpalException(
                    "CATALYST",
                    "The selected style needs E_self from an active Cartesian PIC3D solver. "
                    "Use PIPELINE=\"particles\" for tracking without space charge.");
        }
        pipeline.outputDirectory = fs::absolute(Util::auxiliaryOutputDirectory) / "catalyst";
        pipeline.live            = settings.liveEnabled();
        pipeline.png             = settings.png;
        pipeline.arguments       = {"--extract-every", std::to_string(settings.extractEvery)};
        if (pipeline.live && settings.liveEvery > 1)
            pipeline.arguments.push_back("--live-every=" + std::to_string(settings.liveEvery));
        settings.appendCameraArguments(pipeline.arguments);
        const auto custom    = std::get_if<fs::path>(&settings.geometry);
        const auto requested = std::get_if<bool>(&settings.geometry);
        if (custom) {
            if (!settings.geometryHints.empty())
                throw std::runtime_error("GEOMETRY_HINTS applies only to generated geometry.");
            geometry = inputDir / *custom;
        } else if (requested ? *requested : builtin) {
            auto name = fs::path(context.inputBasename).filename().string();
            geometry  = pipeline.outputDirectory / (name + "_ElementPositions.vtm");
        }

        if (builtin) {
            config = pipeline.outputDirectory / "visualization.json";
            pipeline.arguments.insert(
                    pipeline.arguments.end(), {"--visual-config", config.string()});
        }
        if (ippl::Comm->rank() == 0) {
            if (builtin) {
                fs::create_directories(pipeline.outputDirectory);
                std::vector<std::string> args{
                        (resources / "opalx_viz/config.py").string(),
                        "--deck",
                        inputDir.string(),
                        "--destination",
                        config.string(),
                        "--pipeline",
                        settings.pipeline.string(),
                        "--features",
                        settings.trameFeatures,
                        "--interval",
                        std::to_string(settings.extractEvery)};
                if (pipeline.live) args.push_back("--live");
                if (settings.png) args.push_back("--png");
                if (settings.liveMode == "TRAME") args.push_back("--trame");
                if (hasSelfField) args.push_back("--mesh");
                if (custom || requested)
                    args.push_back(geometry.empty() ? "--no-geometry" : "--geometry");
                if (!settings.customVizDir.empty())
                    args.push_back("--custom-viz-dir=" + settings.customVizDir.string());
                if (!settings.visualPreset.empty())
                    args.push_back("--preset=" + settings.visualPreset);
                settings.appendCameraArguments(args);
                for (const auto& image : settings.pngOutputs) {
                    const auto interval = image.interval ? image.interval : settings.extractEvery;
                    args.insert(args.end(), {"--output", image.name, std::to_string(interval)});
                    args.insert(args.end(), image.options.begin(), image.options.end());
                }
                runPython(std::move(args), "Visualization configuration");
                std::ifstream flags(pipeline.outputDirectory / "scene-requirements");
                if (!(flags >> requirements[0] >> requirements[1]) || !fs::is_regular_file(config))
                    throw std::runtime_error(
                            "Cannot read scene requirements for " + config.string());
            } else {
                requirements = {scene.needsSelfField, !geometry.empty()};
            }
            if (settings.png) fs::create_directories(pipeline.outputDirectory / "png_extracts");
            if (requirements[1] && !custom) {
                auto description = fs::absolute(Util::auxiliaryOutputDirectory)
                                   / (fs::path(context.inputBasename).filename().string()
                                      + "_ElementPositions.json");
                if (!geometryDescriptionWritten)
                    throw std::runtime_error(
                            "The current run did not write " + description.string());
                fs::create_directories(pipeline.outputDirectory);
                std::vector<std::string> args{
                        (resources / "opalx_viz/geometry/prepare_geometry.py").string(),
                        "--from-json", description.string()};
                if (!settings.geometryHints.empty())
                    args.insert(
                            args.end(), {"--hints", (inputDir / settings.geometryHints).string()});
                if (!builtin && fs::is_regular_file(folder / "geometry.py")) {
                    args.insert(args.end(), {"--style", (folder / "geometry.py").string()});
                }
                args.push_back(geometry.string());
                runPython(std::move(args), "Geometry preparation");
            } else if (custom) {
                runPython(
                        {(resources / "opalx_viz/geometry/prepare_geometry.py").string(),
                         geometry.string()},
                        "Geometry validation");
            }
        }
    } catch (const OpalException& e) {
        error = e.what();
    } catch (const std::exception& e) {
        error = e.what();
    }
    opalx::checkCatalystSetup(error);
    MPI_Bcast(requirements.data(), requirements.size(), MPI_INT, 0, ippl::Comm->getCommunicator());
    scene.needsSelfField = requirements[0] != 0;
    if (!config.empty()) {
        std::error_code ec;
        opalx::checkCatalystSetup(
                fs::is_regular_file(config, ec) ? "" : "Cannot read " + config.string());
    }
    if (requirements[1]) {
        std::error_code ec;
        opalx::checkCatalystSetup(
                fs::is_regular_file(geometry, ec) ? ""
                                                  : "Cannot read geometry: " + geometry.string());
        scene.pipeline.arguments.insert(
                scene.pipeline.arguments.end(), {"--geometry", geometry.string()});
    }
    if (settings.liveEnabled() && settings.liveMode != "MANUAL") {
        scene.liveSession = createLiveSession(scene.pipeline.outputDirectory);
        scene.pipeline.arguments.insert(
                scene.pipeline.arguments.end(), {"--desktop-session", scene.liveSession});
    }
    return scene;
}
#endif
