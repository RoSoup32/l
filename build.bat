@echo off
call "C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\Tools\VsDevCmd.bat" -arch=amd64
cl /EHsc /O2 /std:c++17 siege_recoil.cpp /I includes /link /LIBPATH:lib vmm.lib leechcore.lib setupapi.lib ws2_32.lib user32.lib
if %errorlevel% neq 0 (
    echo.
    echo BUILD FAILED!
) else (
    echo.
    echo BUILD SUCCESS! Run siege_recoil.exe
)
pause
