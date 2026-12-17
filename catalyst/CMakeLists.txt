set(scene_destination "${CMAKE_INSTALL_DATADIR}/opalx/catalyst")
set(scene_build_dir "${PROJECT_BINARY_DIR}/${scene_destination}")
file(RELATIVE_PATH scene_relative_dir "${CMAKE_INSTALL_FULL_BINDIR}"
     "${CMAKE_INSTALL_FULL_DATADIR}/opalx/catalyst")
set_property(SOURCE "${PROJECT_SOURCE_DIR}/src/Algorithms/CatalystScene.cpp"
    TARGET_DIRECTORY opalx
    APPEND PROPERTY COMPILE_DEFINITIONS
    "OPALX_CATALYST_BUILD_DIR=\"${scene_build_dir}\""
    "OPALX_CATALYST_RELATIVE_DIR=\"${scene_relative_dir}\"")
# Keep identical Python package roots in the build tree and installed tree.
file(GLOB_RECURSE resources CONFIGURE_DEPENDS RELATIVE "${CMAKE_CURRENT_SOURCE_DIR}"
     "opalx_viz/*.py" "opalx_viz/*.json" "opalx_viz/*.js" "opalx_viz/*.css"
     "opalx_viz/trame/assets/*.png")
foreach(resource IN LISTS resources ITEMS pipeline.py profiles/opalx_scene.py)
    configure_file("${resource}" "${scene_build_dir}/${resource}" COPYONLY)
    get_filename_component(directory "${resource}" DIRECTORY)
    install(FILES "${resource}" DESTINATION "${scene_destination}/${directory}")
endforeach()
