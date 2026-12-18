@echo off
setlocal EnableDelayedExpansion
set "PYINSTALLER_CLEAN=--clean"
if /I "%ARKLAND_INCREMENTAL_FREEZE%"=="1" (
    set "PYINSTALLER_CLEAN="
    echo Empacotamento incremental: reutilizando caches verificados pelo PyInstaller.
)
echo ============================================================
echo  ARKLAND - Server Manager  -  Build Script
echo ============================================================
echo.

:: -- Localiza Python ----------------------------------------------------------
set PYTHON=

:: 0) Python port?til local com tkinter (python-build-standalone)
if exist "%~dp0.python-full\python.exe" (
    set "PYTHON=%~dp0.python-full\python.exe"
    goto :found_python
)

:: 1) venv local
if exist "%~dp0.venv\Scripts\python.exe" (
    set "PYTHON=%~dp0.venv\Scripts\python.exe"
    goto :found_python
)

:: 2) python no PATH
where python >nul 2>&1
if !errorlevel! == 0 (
    for /f "tokens=*" %%P in ('where python') do (
        "%%P" --version >nul 2>&1
        if !errorlevel! == 0 (
            set "PYTHON=%%P"
            goto :found_python
        )
    )
)

:: 3) Locais t?picos de instala??o
for %%V in (313 312 311 310 39) do (
    for %%D in (
        "%LocalAppData%\Programs\Python\Python%%V\python.exe"
        "C:\Python%%V\python.exe"
        "C:\Program Files\Python%%V\python.exe"
    ) do (
        if exist %%D (
            set "PYTHON=%%~D"
            goto :found_python
        )
    )
)

:: 4) Conda / Miniconda
for %%D in (
    "%UserProfile%\miniconda3\python.exe"
    "%UserProfile%\anaconda3\python.exe"
    "C:\ProgramData\miniconda3\python.exe"
    "C:\ProgramData\anaconda3\python.exe"
) do (
    if exist %%D (
        set "PYTHON=%%~D"
        goto :found_python
    )
)

echo [ERRO] Python nao encontrado!
echo Instale Python 3.9+ em https://www.python.org/downloads/
echo Marque "Add Python to PATH" durante a instalacao.
pause
exit /b 1

:found_python
echo Usando Python: %PYTHON%
echo.

:: -- Cria/atualiza venv (apenas se nao for .python-full ou .venv ja existente) 
set USE_VENV=1
if not "x%PYTHON:.python-full=%"=="x%PYTHON%" set USE_VENV=0
if not "x%PYTHON:.venv=%"=="x%PYTHON%" set USE_VENV=0

if %USE_VENV%==1 (
    if not exist "%~dp0.venv\Scripts\python.exe" (
        echo [0/4] Criando ambiente virtual...
        "%PYTHON%" -m venv "%~dp0.venv"
        echo.
    )
    set "PYTHON=%~dp0.venv\Scripts\python.exe"
)

:: -- Instala depend?ncias -----------------------------------------------------
echo [1/4] Instalando dependencias...
"%PYTHON%" -m pip install --upgrade pip --quiet
"%PYTHON%" -m pip install -r "%~dp0requirements.txt" --quiet
"%PYTHON%" -m pip install -r "%~dp0plugin\arkshop_web\requirements.txt" --quiet
"%PYTHON%" -m pip install pyinstaller --quiet
echo       Concluido.
echo.

echo [1a/4] Sincronizando PluginInfo.json a partir de plugin_version.txt...
"%PYTHON%" "%~dp0scripts\sync_plugin_versions.py" --all
if errorlevel 1 (
    echo [AVISO] sync_plugin_versions.py falhou — continuando com versoes existentes.
)
echo.

if "%SKIP_PLUGIN_BUILD%"=="1" (
    echo [1b/4] SKIP_PLUGIN_BUILD=1 — pulando compile CustomShop / CustomDinoDeliver / ArkPlayer ^(DLL existente^).
    echo [1c/4] SKIP_PLUGIN_BUILD=1 — ok.
    echo [1d/4] SKIP_PLUGIN_BUILD=1 — ok.
    echo.
    goto :after_plugin_builds
)

echo [1b/4] Compilando CustomShop.dll...
if defined BUILD_PLUGIN_LIST (
    echo ,%BUILD_PLUGIN_LIST%, | findstr /i /c:",CustomShop," >nul
    if errorlevel 1 goto :skip_customshop_build
)
if not exist "%~dp0plugin\CustomShop\build_cl.bat" goto :plugin_build_failed
if exist "%~dp0plugin\CustomShop\build_cl.bat" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_plugin_build.ps1" -PluginName CustomShop -BuildScript "%~dp0plugin\CustomShop\build_cl.bat"
    set CS_BUILD=!errorlevel!
    if !CS_BUILD! neq 0 goto :plugin_build_failed
    if !CS_BUILD! neq 0 (
        echo [AVISO] build CustomShop falhou — usando DLL existente em plugin\CustomShop\bin\
    ) else (
        echo       CustomShop.dll atualizado em plugin\CustomShop\bin\
    )
) else (
    echo [AVISO] plugin\CustomShop\build_cl.bat nao encontrado — pulando compile do plugin.
)
:skip_customshop_build
echo.

echo [1c/4] Compilando CustomDinoDeliver.dll...
if defined BUILD_PLUGIN_LIST (
    echo ,%BUILD_PLUGIN_LIST%, | findstr /i /c:",CustomDinoDeliver," >nul
    if errorlevel 1 goto :skip_customdinodeliver_build
)
if not exist "%~dp0plugin\CustomDinoDeliver\build_cl.bat" goto :plugin_build_failed
if exist "%~dp0plugin\CustomDinoDeliver\build_cl.bat" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_plugin_build.ps1" -PluginName CustomDinoDeliver -BuildScript "%~dp0plugin\CustomDinoDeliver\build_cl.bat"
    set CD_BUILD=!errorlevel!
    if !CD_BUILD! neq 0 goto :plugin_build_failed
    if !CD_BUILD! neq 0 (
        echo [AVISO] build CustomDinoDeliver falhou — usando DLL existente em plugin\CustomDinoDeliver\bin\
    ) else (
        echo       CustomDinoDeliver.dll atualizado em plugin\CustomDinoDeliver\bin\
    )
) else (
    echo [AVISO] plugin\CustomDinoDeliver\build_cl.bat nao encontrado — pulando compile do plugin.
)
:skip_customdinodeliver_build
echo.

echo [1d/4] Compilando ArkPlayer.dll...
if defined BUILD_PLUGIN_LIST (
    echo ,%BUILD_PLUGIN_LIST%, | findstr /i /c:",ArkPlayer," >nul
    if errorlevel 1 goto :skip_arkplayer_build
)
if not exist "%~dp0plugin\ArkPlayer\build_cl.bat" goto :plugin_build_failed
if exist "%~dp0plugin\ArkPlayer\build_cl.bat" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_plugin_build.ps1" -PluginName ArkPlayer -BuildScript "%~dp0plugin\ArkPlayer\build_cl.bat"
    set AP_BUILD=!errorlevel!
    if !AP_BUILD! neq 0 goto :plugin_build_failed
    if !AP_BUILD! neq 0 (
        echo [AVISO] build ArkPlayer falhou — usando DLL existente em plugin\ArkPlayer\bin\
    ) else (
        echo       ArkPlayer.dll atualizado em plugin\ArkPlayer\bin\
    )
) else (
    echo [AVISO] plugin\ArkPlayer\build_cl.bat nao encontrado — pulando compile do plugin.
)
:skip_arkplayer_build
echo.

echo [1e/4] Building FazendaRecursos.dll...
if defined BUILD_PLUGIN_LIST (
    echo ,%BUILD_PLUGIN_LIST%, | findstr /i /c:",FazendaRecursos," >nul
    if errorlevel 1 goto :skip_fazendarecursos_build
)
if exist "%~dp0plugin\FazendaRecursos\build_cl.bat" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_plugin_build.ps1" -PluginName FazendaRecursos -BuildScript "%~dp0plugin\FazendaRecursos\build_cl.bat"
    set FR_BUILD=!errorlevel!
    if !FR_BUILD! neq 0 (
        echo [ERRO] FazendaRecursos build failed; refusing to package an old DLL.
        exit /b 1
    ) else (
        echo       FazendaRecursos.dll updated in plugin\FazendaRecursos\bin\
    )
) else (
    echo [ERRO] plugin\FazendaRecursos\build_cl.bat not found.
    exit /b 1
)
:skip_fazendarecursos_build
echo.

echo [1f/4] Building Moderation.dll...
if defined BUILD_PLUGIN_LIST (
    echo ,%BUILD_PLUGIN_LIST%, | findstr /i /c:",Moderation," >nul
    if errorlevel 1 goto :skip_moderation_build
)
if exist "%~dp0plugin\Moderation\build_cl.bat" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_plugin_build.ps1" -PluginName Moderation -BuildScript "%~dp0plugin\Moderation\build_cl.bat"
    set MOD_BUILD=!errorlevel!
    if !MOD_BUILD! neq 0 (
        echo [ERRO] Moderation build failed; refusing to package an old DLL.
        exit /b 1
    ) else (
        echo       Moderation.dll updated in plugin\Moderation\bin\
    )
) else (
    echo [ERRO] plugin\Moderation\build_cl.bat not found.
    exit /b 1
)
:skip_moderation_build
echo.

echo [1g/4] Building ArkEventHunt.dll...
if defined BUILD_PLUGIN_LIST (
    echo ,%BUILD_PLUGIN_LIST%, | findstr /i /c:",ArkEventHunt," >nul
    if errorlevel 1 goto :skip_arkeventhunt_build
)
if exist "%~dp0plugin\ArkEventHunt\build_cl.bat" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_plugin_build.ps1" -PluginName ArkEventHunt -BuildScript "%~dp0plugin\ArkEventHunt\build_cl.bat"
    set AEH_BUILD=!errorlevel!
    if !AEH_BUILD! neq 0 (
        echo [ERRO] ArkEventHunt build failed; refusing to package an old DLL.
        exit /b 1
    )
) else (
    echo [ERRO] plugin\ArkEventHunt\build_cl.bat not found.
    exit /b 1
)
:skip_arkeventhunt_build
echo.

echo [1h/4] Building EngramLevel.dll...
if defined BUILD_PLUGIN_LIST (
    echo ,%BUILD_PLUGIN_LIST%, | findstr /i /c:",EngramLevel," >nul
    if errorlevel 1 goto :skip_engramlevel_build
)
if exist "%~dp0plugin\EngramLevel\build_cl.bat" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_plugin_build.ps1" -PluginName EngramLevel -BuildScript "%~dp0plugin\EngramLevel\build_cl.bat"
    set EL_BUILD=!errorlevel!
    if !EL_BUILD! neq 0 (
        echo [ERRO] EngramLevel build failed; refusing to package an old DLL.
        exit /b 1
    )
) else (
    echo [ERRO] plugin\EngramLevel\build_cl.bat not found.
    exit /b 1
)
:skip_engramlevel_build
echo.

echo [1i/4] Building ChatArkland.dll...
if defined BUILD_PLUGIN_LIST (
    echo ,%BUILD_PLUGIN_LIST%, | findstr /i /c:",ChatArkland," >nul
    if errorlevel 1 goto :skip_chatarkland_build
)
if exist "%~dp0plugin\ChatArkland\build_cl.bat" (
    set "CHAT_PYTHON=%PYTHON%"
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_plugin_build.ps1" -PluginName ChatArkland -BuildScript "%~dp0plugin\ChatArkland\build_cl.bat"
    set CHAT_BUILD=!errorlevel!
    if !CHAT_BUILD! neq 0 (
        echo [ERRO] ChatArkland build failed; refusing to package an old DLL.
        exit /b 1
    )
) else (
    echo [ERRO] plugin\ChatArkland\build_cl.bat not found.
    exit /b 1
)
:skip_chatarkland_build
echo.

echo [1j/4] Building StructureLimits.dll + ARKLAND-OwnerIndexer.exe...
if defined BUILD_PLUGIN_LIST (
    echo ,%BUILD_PLUGIN_LIST%, | findstr /i /c:",StructureLimits," >nul
    if errorlevel 1 goto :skip_structurelimits_build
)
if exist "%~dp0plugin\StructureLimits\build_cl.bat" (
    rem build_cl.bat freezes the OwnerIndexer helper with CHAT_PYTHON.
    set "CHAT_PYTHON=%PYTHON%"
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_plugin_build.ps1" -PluginName StructureLimits -BuildScript "%~dp0plugin\StructureLimits\build_cl.bat"
    set SL_BUILD=!errorlevel!
    if !SL_BUILD! neq 0 (
        echo [ERRO] StructureLimits build failed; refusing to package an old DLL.
        exit /b 1
    )
) else (
    echo [ERRO] plugin\StructureLimits\build_cl.bat not found.
    exit /b 1
)
:skip_structurelimits_build
echo.

:after_plugin_builds

:: -- Gera o execut?vel --------------------------------------------------------
echo [2/4] Gerando executavel com PyInstaller (modo onefile)...
"%PYTHON%" -m PyInstaller !PYINSTALLER_CLEAN! --noconfirm "%~dp0ARKLAND-Multi.spec"
if !errorlevel! neq 0 (
    echo [ERRO] PyInstaller falhou. Verifique os erros acima.
    pause
    exit /b 1
)
echo       Executavel: dist\ARKLAND-ServerManager.exe
echo.

echo [2b/4] Gerando ARKLAND-Updater.exe...
"%PYTHON%" -m PyInstaller !PYINSTALLER_CLEAN! --noconfirm "%~dp0ARKLAND-Updater.spec"
if !errorlevel! neq 0 (
    echo [ERRO] PyInstaller falhou ao gerar ARKLAND-Updater.exe.
    pause
    exit /b 1
)
echo       Executavel: dist\ARKLAND-Updater.exe
echo.

echo [2c/4] Gerando HTML do regulamento (Web Store)...
"%PYTHON%" "%~dp0scripts\build_regulamento_html.py"
if !errorlevel! neq 0 (
    echo [ERRO] build_regulamento_html.py falhou.
    pause
    exit /b 1
)
echo.

echo [2d/4] Gerando ARKLAND-WebStore.exe...
"%PYTHON%" -m PyInstaller !PYINSTALLER_CLEAN! --noconfirm "%~dp0ARKLAND-WebStore.spec"
if !errorlevel! neq 0 (
    echo [ERRO] PyInstaller falhou ao gerar ARKLAND-WebStore.exe.
    pause
    exit /b 1
)
echo       Executavel: dist\ARKLAND-WebStore.exe
echo.

:: -- Gera o installer com Inno Setup (se dispon?vel) --------------------------
echo [3/4] Procurando Inno Setup...
set ISCC=

for %%D in (
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    "C:\Program Files\Inno Setup 6\ISCC.exe"
    "C:\Program Files (x86)\Inno Setup 5\ISCC.exe"
    "C:\Program Files\Inno Setup 5\ISCC.exe"
) do (
    if exist %%D (
        set "ISCC=%%~D"
        goto :found_iscc
    )
)

echo       Inno Setup nao encontrado - pulando geracao do installer.
echo       Instale em: https://jrsoftware.org/isinfo.php
goto :build_done

:found_iscc
echo       Inno Setup: %ISCC%
"%ISCC%" /Q "%~dp0setup.iss"
if !errorlevel! neq 0 (
    echo [ERRO] Inno Setup falhou; nenhum instalador anterior deve ser publicado.
    exit /b 1
) else (
    echo       Installer gerado em: installer\
)

:: -- Sincroniza CHANGELOG.md com src/version.py -------------------------------
echo [3b/4] Sincronizando CHANGELOG.md...
"%PYTHON%" "%~dp0scripts\sync_changelog_md.py" --render-only
if !errorlevel! neq 0 (
    echo [AVISO] sync_changelog_md.py falhou — CHANGELOG.md pode estar desatualizado.
)
echo.

:build_done
echo.
echo [4/4] Build concluido!
echo.
echo   EXE standalone : dist\ARKLAND-ServerManager.exe
if exist "%~dp0installer\" (
    echo   Installer       : installer\ARKLAND-ServerManager-Setup-*.exe
)
echo.
goto :eof

:plugin_build_failed
echo [ERRO] Build de plugin falhou ou script oficial ausente; pacote antigo nao sera aceito.
exit /b 1
