# Resolve the bundled Catalyst library and the compiler's MPI installation after install.
if(UNIX)
    file(RELATIVE_PATH relative_libdir "${CMAKE_INSTALL_FULL_BINDIR}" "${CMAKE_INSTALL_FULL_LIBDIR}")
    if(APPLE)
        set(loader_path "@loader_path")
    else()
        set(loader_path "$ORIGIN")
    endif()
    set_property(TARGET opalx_exe APPEND PROPERTY INSTALL_RPATH "${loader_path}/${relative_libdir}")
    set_property(TARGET opalx_exe PROPERTY INSTALL_RPATH_USE_LINK_PATH TRUE)
endif()

set(scene_destination "${CMAKE_INSTALL_DATADIR}/opalx/catalyst")
set(scene_build_dir "${PROJECT_BINARY_DIR}/${scene_destination}")
set(build_lib_dir "${PROJECT_BINARY_DIR}/${CMAKE_INSTALL_LIBDIR}")
if(IS_ABSOLUTE "${CMAKE_INSTALL_DATADIR}")
    set(scene_build_dir "${PROJECT_BINARY_DIR}/share/opalx/catalyst")
endif()
if(IS_ABSOLUTE "${CMAKE_INSTALL_LIBDIR}")
    set(build_lib_dir "${PROJECT_BINARY_DIR}/lib")
endif()
set(OPALX_CATALYST_RESOURCES "${scene_build_dir}" PARENT_SCOPE)
file(RELATIVE_PATH scene_relative_dir "${CMAKE_INSTALL_FULL_BINDIR}"
     "${CMAKE_INSTALL_FULL_DATADIR}/opalx/catalyst")
set_property(SOURCE "${PROJECT_SOURCE_DIR}/src/Algorithms/CatalystScene.cpp"
    TARGET_DIRECTORY opalx_run
    APPEND PROPERTY COMPILE_DEFINITIONS
    "OPALX_CATALYST_BUILD_DIR=\"${scene_build_dir}\""
    "OPALX_CATALYST_RELATIVE_DIR=\"${scene_relative_dir}\"")
# Keep identical Python package roots in the build tree and installed tree.
file(GLOB_RECURSE resources CONFIGURE_DEPENDS RELATIVE "${CMAKE_CURRENT_SOURCE_DIR}"
     "opalx_viz/*.py" "opalx_viz/*.json" "opalx_viz/*.js" "opalx_viz/*.css"
     "opalx_viz/trame/assets/*.png")
list(APPEND resources pipeline.py profiles/opalx_scene.py)
foreach(resource IN LISTS resources)
    configure_file("${resource}" "${scene_build_dir}/${resource}" COPYONLY)
endforeach()

find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
set(components geometry)
if(OPALX_INSTALL_TRAME)
    list(APPEND components trame)
endif()
set(OPALX_PVPYTHON_EXECUTABLE "" CACHE FILEPATH "Override the matching ParaView pvpython for the Trame build")
set(setup "${CMAKE_CURRENT_BINARY_DIR}/Python.cmake")
configure_file(Python.cmake.in "${setup}" @ONLY)
execute_process(COMMAND "${CMAKE_COMMAND}" -Dstep=check -P "${setup}" COMMAND_ERROR_IS_FATAL ANY)

# Keep network access in the build. Installation only uses verified, cached wheels.
set(records)
foreach(component IN LISTS components)
    set(record "${CMAKE_CURRENT_BINARY_DIR}/python-cache/${component}.json")
    add_custom_command(OUTPUT "${record}"
        COMMAND "${CMAKE_COMMAND}" "-Dstep=${component}" -P "${setup}"
        DEPENDS "${setup}" python_setup.py "requirements/${component}.txt"
                opalx_viz/geometry/__init__.py opalx_viz/trame/dependencies.py opalx_viz/live/launcher.py
        COMMENT "Preparing OPALX ${component} dependencies" VERBATIM)
    add_custom_target(opalx_viz_${component} DEPENDS "${record}")
    list(APPEND records "${record}")
endforeach()
add_custom_command(OUTPUT "${scene_build_dir}/python-dependencies.json"
    BYPRODUCTS "${scene_build_dir}/python"
    COMMAND "${CMAKE_COMMAND}" -Dstep=publish -P "${setup}"
    DEPENDS "${setup}" ${records} VERBATIM)
add_custom_target(opalx_viz_python ALL DEPENDS "${scene_build_dir}/python-dependencies.json")
add_dependencies(opalx_exe opalx_viz_python)
# Only replace installed scripts once their dependencies have passed validation.
install(SCRIPT "${setup}")
foreach(resource IN LISTS resources)
    get_filename_component(directory "${resource}" DIRECTORY)
    install(FILES "${resource}" DESTINATION "${scene_destination}/${directory}")
endforeach()
