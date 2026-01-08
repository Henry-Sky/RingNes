cmake_minimum_required(VERSION 3.20)
project(RingNes)

set(CMAKE_CXX_STANDARD 20)

if(MSVC)
    message(STATUS "使用MSVC构建项目")
    add_compile_options(/utf-8)
endif()

# set(CMAKE_PREFIX_PATH "C:\\Users\\Henry\\Library\\qt-6.11\\lib\\cmake")
set(Qt6_ROOT "C:/Users/Henry/Library/qt-6.11")

find_package(Qt6 REQUIRED COMPONENTS Core Widgets)

add_executable(RingNes
        main.cpp)

target_link_libraries(RingNes
        Qt6::Core
        Qt6::Widgets)