# Lumen Test (LumenTest.dll), the FFGL host's own test plugin, built with the FFGL SDK commit
# Magic Moire Studio's resolume/CMakeLists.txt pins (read from there, so the two never differ).
#   cmake -S tests/ffgl -B build/ffgl/test
#   cmake --build build/ffgl/test --config Release
# tools/build_ffgl.py builds it and Magic Moire Studio's plugins.
cmake_minimum_required(VERSION 3.20)
project(LumenTestPlugin LANGUAGES C CXX)

file(READ ${CMAKE_CURRENT_SOURCE_DIR}/../../vendor/MagicMoireStudio/resolume/CMakeLists.txt MOIRE_CMAKE)
string(REGEX MATCH "GIT_TAG +([0-9a-f]+)" _ ${MOIRE_CMAKE})
set(FFGL_COMMIT ${CMAKE_MATCH_1})
if(NOT FFGL_COMMIT)
    message(FATAL_ERROR "no FFGL SDK commit found in vendor/MagicMoireStudio/resolume/CMakeLists.txt")
endif()

include(FetchContent)
FetchContent_Declare(ffgl
    GIT_REPOSITORY https://github.com/resolume/ffgl.git
    GIT_TAG        ${FFGL_COMMIT}
    GIT_SHALLOW    FALSE
    SOURCE_SUBDIR  none)
FetchContent_MakeAvailable(ffgl)
set(FFGL ${ffgl_SOURCE_DIR})

add_library(LumenTest MODULE LumenTest.cpp ${FFGL}/source/lib/FFGLSDK.cpp)
target_include_directories(LumenTest PRIVATE ${FFGL}/source/lib)
target_compile_features(LumenTest PRIVATE cxx_std_17)
set_target_properties(LumenTest PROPERTIES PREFIX "")
if(WIN32)
    target_sources(LumenTest PRIVATE LumenTest.def)
    target_include_directories(LumenTest PRIVATE ${FFGL}/deps/glew-2.1.0/include)
    target_compile_definitions(LumenTest PRIVATE GLEW_STATIC WIN32 _WINDOWS _USRDLL NOMINMAX)
    target_link_libraries(LumenTest PRIVATE ${FFGL}/deps/glew-2.1.0/lib/Release/x64/glew32s.lib opengl32)
    # the crash on purpose must be a real access violation the host catches, not optimized away
    target_compile_options(LumenTest PRIVATE /EHa)
endif()
