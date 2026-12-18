cmake_minimum_required(VERSION 3.22)
project(ConcordeOrchestra VERSION 1.0.0 LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
add_subdirectory("${JUCE_PATH}" "${CMAKE_BINARY_DIR}/JUCE" EXCLUDE_FROM_ALL)
juce_add_plugin(Orchestra
    COMPANY_NAME "Concorde"
    BUNDLE_ID "org.sakuraentropia.concorde.orchestra"
    PLUGIN_MANUFACTURER_CODE Cncd PLUGIN_CODE Ocha
    FORMATS VST3 PRODUCT_NAME "Concorde Orchestra"
    IS_SYNTH TRUE NEEDS_MIDI_INPUT TRUE NEEDS_MIDI_OUTPUT FALSE
    COPY_PLUGIN_AFTER_BUILD FALSE)

target_sources(Orchestra PRIVATE Orchestra.cpp)
target_compile_definitions(Orchestra PUBLIC JUCE_WEB_BROWSER=0 JUCE_USE_CURL=0 JUCE_VST3_CAN_REPLACE_VST2=0)
target_link_libraries(Orchestra PRIVATE juce::juce_audio_processors PUBLIC juce::juce_recommended_config_flags)
add_custom_command(TARGET Orchestra_VST3 POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E make_directory "$<TARGET_FILE_DIR:Orchestra_VST3>/../Resources"
    COMMAND ${CMAKE_COMMAND} -E copy_if_different
        "${CMAKE_CURRENT_SOURCE_DIR}/TimGM6mb.sf2" "${CMAKE_CURRENT_SOURCE_DIR}/TimGM6mb.NOTICE"
        "$<TARGET_FILE_DIR:Orchestra_VST3>/../Resources")
if(APPLE)
    add_custom_command(TARGET Orchestra_VST3 POST_BUILD
        COMMAND /usr/bin/codesign --force --sign - "$<TARGET_FILE_DIR:Orchestra_VST3>/../..")
endif()
