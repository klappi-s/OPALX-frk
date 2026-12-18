file(RELATIVE_PATH _relPath "${PROJECT_SOURCE_DIR}" "${CMAKE_CURRENT_SOURCE_DIR}")
message(STATUS "Adding unit tests found in ${_relPath}")

add_opalx_test(TestPolynomialTimeDependence USE_GTEST_MAIN)
add_opalx_test(TestSinusoidalTimeDependence USE_GTEST_MAIN)
add_opalx_test(TestSplineTimeDependence USE_GTEST_MAIN)
add_opalx_test(TestQuaternion USE_GTEST_MAIN)
add_opalx_test(TestCoordinateSystemTrafo USE_GTEST_MAIN)
add_opalx_test(TestGeneralElementMapping USE_GTEST_MAIN)
add_opalx_test(TestBeamStop USE_GTEST_MAIN)
add_opalx_test(TestTrackReferenceStep USE_GTEST_MAIN)
add_opalx_test(TestBunchReference USE_GTEST_MAIN)

if(OPALX_ENABLE_CATALYST)
    add_opalx_test(TestMagnetSteering USE_GTEST_MAIN LABELS catalyst)
    target_compile_definitions(TestMagnetSteering PRIVATE
        OPALX_MAGNET_TEST_SCRIPT="${CMAKE_CURRENT_SOURCE_DIR}/../Catalyst/SteerMagnets.py")
    add_opalx_test(TestRFSteering LABELS catalyst)
    target_compile_definitions(TestRFSteering PRIVATE
        OPALX_RF_TEST_SCRIPT="${CMAKE_CURRENT_SOURCE_DIR}/../Catalyst/SteerCavities.py")
endif()
