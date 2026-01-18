cmake_minimum_required(VERSION 4.0)
project(RingNes)

set(CMAKE_CXX_STANDARD 20)

set(CMAKE_AUTOMOC ON)   # 自动处理 Q_OBJECT 宏
set(CMAKE_AUTORCC ON)   # 如果使用资源文件
set(CMAKE_AUTOUIC ON)   # 如果使用 UI 文件

if (MSVC)
    message(STATUS "使用 MSVC 构建项目")
    set(Qt6_ROOT "C:/Users/Henry/Library/qt-6.11")
    add_compile_options(/utf-8)
elseif (CMAKE_CXX_COMPILER_ID MATCHES "Clang")
    message(STATUS "使用 ${CMAKE_CXX_COMPILER_ID} 构建项目")
    set(Qt6_ROOT "/usr/local/Qt-6.10.1")
endif ()

if(CMAKE_BUILD_TYPE STREQUAL "Debug")
    add_compile_definitions(DEBUG_MODE)
endif()

find_package(Qt6 REQUIRED COMPONENTS
        Core
        Widgets
)

add_executable(RingNes
        main.cpp
        src/RingWindow.cpp
        include/RingWindow.h
        src/FPSCounter.cpp
        include/FPSCounter.h
        src/Bus.cpp
        include/Bus.h
        src/CPU.cpp
        include/CPU.h
)

target_link_libraries(RingNes
        Qt6::Core
        Qt6::Widgets
)