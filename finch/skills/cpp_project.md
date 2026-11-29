---
name: cpp_project
description: Building, testing and fixing a small C/C++ project (g++/clang++, CMake, make)
---
# Small C/C++ project
- Look for the build first: CMakeLists.txt → `cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug && cmake --build build`; Makefile → `make`. Otherwise compile directly: `g++ -std=c++17 -Wall -Wextra -g -O0 -o app *.cpp`.
- Always keep `-g -O0` while debugging, so the `debug` tool can show lines and variables.
- Tests: `ctest --test-dir build --output-on-failure` for CMake; or build and run the test binary directly.
- Compile errors: fix the FIRST error only, then rebuild. Later errors are often consequences of it.
- Crash (segfault/abort): run `debug(target="./app")` with no breakpoints: it stops at the crash with backtrace and locals. Memory bugs: rebuild with `-fsanitize=address,undefined` and rerun.
- Wrong output: `debug(target="./app", breakpoints=["file.cpp:42 if i == 3"], commands=["p var"])`.
