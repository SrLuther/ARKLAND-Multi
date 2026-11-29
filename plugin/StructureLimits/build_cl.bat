@echo off
setlocal
call "%~dp0build_plugin_probe.bat"
if errorlevel 1 exit /b 1
if not exist "%~dp0bin" mkdir "%~dp0bin"
copy /Y "%TEMP%\ARKLAND-StructureLimits-plugin-probe\StructureLimits.dll" "%~dp0bin\StructureLimits.dll" >nul
if errorlevel 1 exit /b 1
copy /Y "%~dp0configs\PluginInfo.json" "%~dp0bin\PluginInfo.json" >nul
if errorlevel 1 exit /b 1
echo StructureLimits package ready. New installations remain disabled.
exit /b 0
