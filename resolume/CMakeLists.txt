# Builds the Resolume plugins (FFGL 2), "Moire Pattern" (an effect) and "Moire Synth" (a source):
#   Windows: MoirePattern.dll, MoireSynth.dll
#   macOS:   MoirePattern.bundle, MoireSynth.bundle (universal: Apple Silicon + Intel)
#
#   python tools/build_ffgl.py      (Windows: into build/ffgl/moire, where the tests look)
#   or: cmake -S resolume -B build/ffgl/moire && cmake --build build/ffgl/moire --config Release
cmake_minimum_required(VERSION 3.20)

set(CMAKE_OSX_ARCHITECTURES "arm64;x86_64" CACHE STRING "")
set(CMAKE_OSX_DEPLOYMENT_TARGET "10.15" CACHE STRING "")

project(MoirePlugins LANGUAGES C CXX)

# Resolume's FFGL SDK, pinned. SOURCE_SUBDIR points at a folder without a
# CMakeLists.txt, so only the sources are fetched (its own CMake builds static libs).
include(FetchContent)
FetchContent_Declare(ffgl
    GIT_REPOSITORY https://github.com/resolume/ffgl.git
    GIT_TAG        5b6e07840277df9ec35a228b9eb067636316350f
    GIT_SHALLOW    FALSE
    SOURCE_SUBDIR  none)
FetchContent_MakeAvailable(ffgl)
set(FFGL ${ffgl_SOURCE_DIR})

# One plugin per module: ../shaders/MoireField.glsl (shared with the app) + <name>.frag
# embedded as a C++ string (k<name>Frag in <name>Frag.h, re-made when either changes),
# <name>.cpp, the FFGL SDK.
set(FIELD_GLSL ${CMAKE_CURRENT_SOURCE_DIR}/../shaders/MoireField.glsl)
function(moire_plugin name bundle_id)
    foreach(f ${FIELD_GLSL} ${CMAKE_CURRENT_SOURCE_DIR}/${name}.frag)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${f})
    endforeach()
    file(READ ${FIELD_GLSL} FIELD)
    file(READ ${CMAKE_CURRENT_SOURCE_DIR}/${name}.frag FRAG)
    # two adjacent literals: MSVC caps each one at 16 KB
    file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/${name}Frag.h
        "#pragma once
static const char* k${name}Frag = R\"MOIREFRAG(
${FIELD}
)MOIREFRAG\"
    R\"MOIREFRAG(${FRAG})MOIREFRAG\";
")

    add_library(${name} MODULE
        ${name}.cpp
        ${FFGL}/source/lib/FFGLSDK.cpp)   # the whole SDK, as one unity file
    target_include_directories(${name} PRIVATE ${FFGL}/source/lib ${CMAKE_CURRENT_BINARY_DIR})
    target_compile_features(${name} PRIVATE cxx_std_17)
    set_target_properties(${name} PROPERTIES PREFIX "")

    if(WIN32)
        target_sources(${name} PRIVATE MoirePattern.def)   # exports plugMain; fits every plugin
        target_include_directories(${name} PRIVATE ${FFGL}/deps/glew-2.1.0/include)
        target_compile_definitions(${name} PRIVATE GLEW_STATIC WIN32 _WINDOWS _USRDLL NOMINMAX)
        target_link_libraries(${name} PRIVATE ${FFGL}/deps/glew-2.1.0/lib/Release/x64/glew32s.lib opengl32)
    elseif(APPLE)
        set_target_properties(${name} PROPERTIES
            BUNDLE TRUE
            BUNDLE_EXTENSION bundle
            MACOSX_BUNDLE_INFO_PLIST ${CMAKE_CURRENT_SOURCE_DIR}/Info.plist.in
            MACOSX_BUNDLE_GUI_IDENTIFIER ${bundle_id}
            MACOSX_BUNDLE_BUNDLE_NAME ${name})
        target_compile_definitions(${name} PRIVATE TARGET_OS_MAC=1)
        target_link_libraries(${name} PRIVATE "-framework OpenGL" "-framework Cocoa")
    endif()
endfunction()

moire_plugin(MoirePattern com.magicmoirestudio.moirepattern)   # one pattern layer
moire_plugin(MoireSynth com.magicmoirestudio.moiresynth)       # carriers A and B interfering
