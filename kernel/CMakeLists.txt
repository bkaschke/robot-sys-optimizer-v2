cmake_minimum_required(VERSION 3.27)
project(rso_kernel LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(Python 3.12 REQUIRED COMPONENTS Interpreter Development.Module)
# The conda env's C++ libraries live in <env>/Library on Windows.
cmake_path(GET Python_EXECUTABLE PARENT_PATH ENV_ROOT)
list(APPEND CMAKE_PREFIX_PATH "${ENV_ROOT}/Library")

execute_process(COMMAND "${Python_EXECUTABLE}" -m nanobind --cmake_dir
                OUTPUT_STRIP_TRAILING_WHITESPACE OUTPUT_VARIABLE nanobind_ROOT)
find_package(nanobind CONFIG REQUIRED)
find_package(pinocchio CONFIG REQUIRED)
find_package(coal CONFIG REQUIRED)

nanobind_add_module(_core NB_STATIC src/module.cpp)
target_link_libraries(_core PRIVATE pinocchio::pinocchio coal::coal)
if(MSVC)
  target_compile_options(_core PRIVATE /bigobj /permissive- /EHsc)
  target_compile_definitions(_core PRIVATE NOMINMAX _USE_MATH_DEFINES)
endif()
install(TARGETS _core LIBRARY DESTINATION rso_kernel)
