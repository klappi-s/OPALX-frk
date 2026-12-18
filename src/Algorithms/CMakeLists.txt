set (_SRCS
    AbstractTimeDependence.cpp
    BeamStop.cpp
    BunchReference.cpp
    CavityAutophaser.cpp
    GeneralElementMapping.cpp
    ParallelTracker.cpp
    PartData.cpp
    PolynomialTimeDependence.cpp
    SplineTimeDependence.cpp
    SinusoidalTimeDependence.cpp
    StepSizeConfig.cpp
    CoordinateSystemTrafo.cpp
    Quaternion.cpp
)

set (HDRS
    AbstractTimeDependence.h
    BeamStop.h
    BunchReference.h
    CavityAutophaser.h
    GeneralElementMapping.h
    ParallelTracker.h
    PartData.h
    PolynomialTimeDependence.h
    SplineTimeDependence.h
    SinusoidalTimeDependence.h
    StepSizeConfig.h
    Matrix.h
    CoordinateSystemTrafo.h
    Quaternion.hpp
)

opalx_include_source_directory()

target_sources(opalx_run PRIVATE ${_SRCS} CatalystSettings.cpp)
list(APPEND HDRS CatalystSettings.h)
target_sources(opalx_run PRIVATE CatalystScene.cpp CatalystTracking.cpp
               ElementVizRegistry.cpp ElementSteering.cpp SteeringParameter.cpp)
if(OPALX_ENABLE_CATALYST)
    list(APPEND HDRS CatalystScene.h CatalystTracking.h ElementVizRegistry.h ElementSteering.h SteeringParameter.h)
endif()

install (FILES ${HDRS} DESTINATION "${CMAKE_INSTALL_PREFIX}/include/Algorithms")
