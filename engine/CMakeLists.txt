cmake_minimum_required(VERSION 3.20)
project(ezcalc C)

# libezcalc computation core, forked from nec2c (GPL-2, commit 55be1e0,
# https://github.com/KJ7LNW/nec2c) with LAPACK/OpenBLAS LU replacing the
# original Crout factorization. See src/COPYING.
add_executable(ezcalc
  src/calculations.c src/fields.c src/geometry.c src/ground.c src/input.c
  src/main.c src/matrix.c src/misc.c src/network.c src/radiation.c
  src/shared.c src/somnec.c
)
target_compile_definitions(ezcalc PRIVATE "PACKAGE_STRING=\"ezcalc 0.1.0\"")
target_compile_options(ezcalc PRIVATE -O2 -Wall)
find_package(OpenMP REQUIRED COMPONENTS C)
target_link_libraries(ezcalc m lapacke openblas OpenMP::OpenMP_C)
