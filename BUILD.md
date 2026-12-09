# Siege Recoil C++ Build

## Requirements
- Visual Studio 2022 (or Build Tools with MSVC)
- MemProcFS SDK (vmmdll.h, vmm.lib, leechcore.lib)
- FPGA DMA board connected
- KMBox B Pro on USB

## Setup
1. Download MemProcFS release from https://github.com/ufrisk/MemProcFS/releases
2. Copy `vmmdll.h` to `includes/`
3. Copy `vmm.lib` and `leechcore.lib` to `lib/`
4. Copy all DLLs (vmm.dll, leechcore.dll, FTD3XX.dll, etc) next to the exe

## Build with CMake
```
mkdir build && cd build
cmake .. -G "Visual Studio 17 2022" -A x64
cmake --build . --config Release
```

## Build with MSVC directly
```
cl /EHsc /O2 /std:c++17 siege_recoil.cpp /I includes /link /LIBPATH:lib vmm.lib leechcore.lib setupapi.lib ws2_32.lib
```

## Run
Put the exe next to the MemProcFS DLLs and run it.
