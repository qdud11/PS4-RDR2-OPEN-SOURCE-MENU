@echo off
setlocal EnableExtensions
set "ROOT=%~dp0"
set "OO_PS4_TOOLCHAIN=%ROOT%toolchain\OpenOrbis-PS4Toolchain"
set "LLVM_MINGW_ROOT=%ROOT%toolchain\LLVM-MinGW"
set "SRC=%ROOT%src"
if defined BUILD_DIR (
    set "OUT=%BUILD_DIR%"
) else (
    set "OUT=%ROOT%build"
)
set "CLANG=%LLVM_MINGW_ROOT%\bin\clang.exe"
set "LLD=%LLVM_MINGW_ROOT%\bin\ld.lld.exe"
set "FSELF=%OO_PS4_TOOLCHAIN%\bin\windows\create-fself.exe"
set "PATH=%LLVM_MINGW_ROOT%\bin;%PATH%"

if not exist "%CLANG%" (
    echo ERROR: bundled LLVM-MinGW compiler is missing.
    exit /b 2
)
if not exist "%LLD%" (
    echo ERROR: bundled LLVM-MinGW linker is missing.
    exit /b 2
)
if not exist "%OO_PS4_TOOLCHAIN%\link.x" (
    echo ERROR: bundled OpenOrbis linker script is missing.
    exit /b 2
)
if not exist "%FSELF%" (
    echo ERROR: bundled create-fself tool is missing.
    exit /b 2
)

if not exist "%OUT%" mkdir "%OUT%"
if errorlevel 1 exit /b 2
if exist "%OUT%\objects.rsp" del /q "%OUT%\objects.rsp"
type nul > "%OUT%\objects.rsp"

for %%S in ("%SRC%\*.c") do (
    if exist "%%~fS" (
        echo Compiling %%~nxS
        "%CLANG%" --target=x86_64-pc-freebsd12-elf -fPIC -funwind-tables -c -O2 -mstackrealign -isysroot "%OO_PS4_TOOLCHAIN%" -isystem "%OO_PS4_TOOLCHAIN%\include" -I "%SRC%" -o "%OUT%\%%~nS.o" "%%~fS"
        if errorlevel 1 goto :failed
        >> "%OUT%\objects.rsp" echo %%~nS.o
    )
)

pushd "%OUT%"
"%LLD%" -m elf_x86_64 -pie --script "%OO_PS4_TOOLCHAIN%\link.x" -e _init --eh-frame-hdr -L"%OO_PS4_TOOLCHAIN%\lib" -lSceLibcInternal -lkernel -lSceSysmodule -lGoldHEN_Hook @objects.rsp "%OO_PS4_TOOLCHAIN%\lib\crtprx.o" -o NEWYORKGOONER_CUSA15698_0114.elf
if errorlevel 1 (
    popd
    goto :failed
)
"%FSELF%" "-in=%OUT%\NEWYORKGOONER_CUSA15698_0114.elf" "-out=%OUT%\NEWYORKGOONER_CUSA15698_0114.oelf" "--lib=%OUT%\NEWYORKGOONER_CUSA15698_0114.prx" "--paid=0x3800000000000011"
if errorlevel 1 (
    popd
    goto :failed
)
popd

echo Build complete: %OUT%\NEWYORKGOONER_CUSA15698_0114.prx
exit /b 0

:failed
echo Build failed.
exit /b 1
