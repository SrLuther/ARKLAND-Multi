@echo off
setlocal

set "PLUGIN_DIR=%~dp0"
set "SDK_ROOT=%PLUGIN_DIR%..\CustomShop\ArkServerAPI"
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" (
    echo ERROR: vswhere.exe nao encontrado.
    exit /b 1
)

for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS_DIR=%%i"
if not defined VS_DIR (
    echo ERROR: Visual Studio com C++ nao encontrado.
    exit /b 1
)

set "BUILD_DIR=%TEMP%\ARKLAND-Moderation-world-transform-tests"
if not exist "%BUILD_DIR%" mkdir "%BUILD_DIR%"
call "%VS_DIR%\VC\Auxiliary\Build\vcvarsall.bat" x64
if errorlevel 1 exit /b 1

pushd "%BUILD_DIR%"
cl /nologo /std:c++20 /EHsc /DUNICODE /D_UNICODE /DARK_GAME /D_DISABLE_CONSTEXPR_MUTEX_CONSTRUCTOR /I"%SDK_ROOT%\version\Core\Public" /I"%SDK_ROOT%" "%PLUGIN_DIR%tests\world_transform_tests.cpp" /Fe:ModerationWorldTransformTests.exe
if errorlevel 1 goto :error
".\ModerationWorldTransformTests.exe"
if errorlevel 1 goto :error
popd
echo Moderation world transform and transport policy tests passed.
exit /b 0

:error
popd
exit /b 1
