cmake_minimum_required(VERSION 3.16)

# Keep WiFi credentials out of the tracked config: if secrets.defaults exists,
# it is layered on top of sdkconfig.defaults. See secrets.defaults.example.
set(SDKCONFIG_DEFAULTS "sdkconfig.defaults")
if(EXISTS "${CMAKE_CURRENT_LIST_DIR}/secrets.defaults")
    list(APPEND SDKCONFIG_DEFAULTS "secrets.defaults")
endif()

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(s3_ov2640)
