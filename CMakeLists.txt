cmake_minimum_required(VERSION 3.15)
project(SiegeRecoil LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_executable(siege_recoil siege_recoil.cpp)

target_include_directories(siege_recoil PRIVATE
    ${CMAKE_SOURCE_DIR}/includes
)

target_link_directories(siege_recoil PRIVATE
    ${CMAKE_SOURCE_DIR}/lib
)

target_link_libraries(siege_recoil PRIVATE
    vmm
    leechcore
    setupapi
    ws2_32
)
