@echo off
setlocal
call "%~dp0build_plugin_probe.bat"
if errorlevel 1 exit /b 1
if not defined OWNER_INDEXER_PYTHON set "OWNER_INDEXER_PYTHON=%CHAT_PYTHON%"
if not defined OWNER_INDEXER_PYTHON (
    echo ERROR: Defina OWNER_INDEXER_PYTHON com o Python do ambiente do projeto.
    exit /b 1
)
"%OWNER_INDEXER_PYTHON%" -m PyInstaller --noconfirm --distpath "%~dp0bin" --workpath "%~dp0obj\owner-indexer" "%~dp0OwnerIndexer.spec"
if errorlevel 1 exit /b 1
if not exist "%~dp0bin\ARKLAND-OwnerIndexer.exe" exit /b 1
if not exist "%~dp0bin" mkdir "%~dp0bin"
copy /Y "%TEMP%\ARKLAND-StructureLimits-plugin-probe\StructureLimits.dll" "%~dp0bin\StructureLimits.dll" >nul
if errorlevel 1 exit /b 1
copy /Y "%~dp0configs\PluginInfo.json" "%~dp0bin\PluginInfo.json" >nul
if errorlevel 1 exit /b 1
echo StructureLimits package ready. Manager installs enable observation only; enforcement remains disabled.
exit /b 0
