# -----------------------------------------------------------------------------
# unit_test/CMakeLists.txt
#
# Configures and adds unit tests. This file assumes OPALX_ENABLE_UNIT_TESTS is ON.
# -----------------------------------------------------------------------------

if(NOT TARGET GTest::gtest)
  message(FATAL_ERROR "❌ GoogleTest not found. Check Dependencies.cmake.")
endif()

include(GoogleTest)

if(NOT TARGET opalx_test_support)
  add_library(opalx_test_support INTERFACE)
  target_include_directories(opalx_test_support
                             INTERFACE $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}>)
  add_library(opalx::test_support ALIAS opalx_test_support)
endif()

include("${CMAKE_CURRENT_LIST_DIR}/cmake/AddOPALXTest.cmake")

add_subdirectory(OpalParser)

add_subdirectory(AbsBeamline)
add_subdirectory(BeamlineCore)
add_subdirectory(BeamlineGeometry)
add_subdirectory(Distribution)
add_subdirectory(Fields)
add_subdirectory(Physics)
add_subdirectory(Utilities)
add_subdirectory(Structure)
add_subdirectory(Algorithms)
add_subdirectory(PartBunch)
add_subdirectory(SpaceCharge)
add_subdirectory(BasicActions)
add_subdirectory(Elements)
add_subdirectory(Lines)
add_subdirectory(Moments)
add_subdirectory(Processes)
add_subdirectory(Steppers)
add_subdirectory(Track)

if(OPALX_ENABLE_CATALYST)
  find_package(Python3 QUIET COMPONENTS Interpreter)
  if(Python3_Interpreter_FOUND)
    add_test(NAME TestCatalystPython COMMAND "${Python3_EXECUTABLE}" -I -B
             "${CMAKE_CURRENT_SOURCE_DIR}/Catalyst/TestPython.py" "${OPALX_CATALYST_RESOURCES}")
    add_test(NAME TestCatalystPresets COMMAND "${CMAKE_COMMAND}"
             "-Dresources=${OPALX_CATALYST_RESOURCES}" -P "${CMAKE_CURRENT_SOURCE_DIR}/Catalyst/RunPresets.cmake")
    set_tests_properties(TestCatalystPython TestCatalystPresets PROPERTIES LABELS "unit;catalyst"
                         ENVIRONMENT "PYTHONDONTWRITEBYTECODE=1" TIMEOUT 30)
  endif()
  if(OPALX_PVPYTHON_EXECUTABLE)
    set(test_pvpython "${OPALX_PVPYTHON_EXECUTABLE}")
  else()
    find_program(test_pvpython NAMES pvpython NO_CACHE)
  endif()
  if(test_pvpython)
    add_test(NAME TestCatalystCameraLayout COMMAND "${test_pvpython}"
             --force-offscreen-rendering "${CMAKE_CURRENT_SOURCE_DIR}/Catalyst/TestCameraLayout.py")
    add_test(NAME TestCatalystBrowserData COMMAND "${test_pvpython}"
             --force-offscreen-rendering "${CMAKE_CURRENT_SOURCE_DIR}/Catalyst/TestBrowserData.py")
    set_tests_properties(TestCatalystCameraLayout TestCatalystBrowserData PROPERTIES LABELS "unit;catalyst"
                         ENVIRONMENT "PYTHONDONTWRITEBYTECODE=1;OPALX_CATALYST_RESOURCES=${OPALX_CATALYST_RESOURCES}"
                         TIMEOUT 120)
    get_filename_component(pv_bin "${test_pvpython}" DIRECTORY)
    if(EXISTS "${test_pvpython}-real" AND EXISTS "${pv_bin}/../lib/libcatalyst.so")
      set_tests_properties(TestCatalystCameraLayout TestCatalystBrowserData PROPERTIES
                           ENVIRONMENT_MODIFICATION "LD_LIBRARY_PATH=path_list_prepend:${pv_bin}/../lib")
    endif()
  endif()
endif()

add_subdirectory(tps)

add_subdirectory(install)
