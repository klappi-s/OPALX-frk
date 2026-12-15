set(scene_destination "${CMAKE_INSTALL_DATADIR}/opalx/catalyst")
set(scene_build_dir "${PROJECT_BINARY_DIR}/${scene_destination}")
file(RELATIVE_PATH scene_relative_dir "${CMAKE_INSTALL_FULL_BINDIR}"
     "${CMAKE_INSTALL_FULL_DATADIR}/opalx/catalyst")
set_property(SOURCE "${PROJECT_SOURCE_DIR}/src/Algorithms/CatalystScene.cpp"
    TARGET_DIRECTORY opalx
    APPEND PROPERTY COMPILE_DEFINITIONS
    "OPALX_CATALYST_BUILD_DIR=\"${scene_build_dir}\""
    "OPALX_CATALYST_RELATIVE_DIR=\"${scene_relative_dir}\"")
file(GLOB_RECURSE profiles CONFIGURE_DEPENDS RELATIVE "${CMAKE_CURRENT_SOURCE_DIR}"
     "profiles/*.py" "profiles/browser/*.js" "profiles/browser/*.css" "profiles/requires-self-field" "profiles/*/requires-self-field")
foreach(resource IN LISTS profiles ITEMS prepare_geometry.py start_desktop.py host_service.py paraview/bunch_transform_filter.py)
    configure_file("${resource}" "${scene_build_dir}/${resource}" COPYONLY)
    get_filename_component(directory "${resource}" DIRECTORY)
    install(FILES "${resource}" DESTINATION "${scene_destination}/${directory}")
endforeach()
set(converter "${PROJECT_SOURCE_DIR}/tools/element_positions/element_positions.py")
configure_file("${converter}" "${scene_build_dir}/element_positions.py" COPYONLY)
install(FILES "${converter}" DESTINATION "${scene_destination}")
