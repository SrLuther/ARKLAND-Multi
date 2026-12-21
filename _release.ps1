<#
.SYNOPSIS
    Script de release ARKLAND - Server Manager

.DESCRIPTION
    Ponto de entrada ÚNICO para publicar uma nova versão.
    
    WORKFLOW:
      1. Adicione a entrada do novo changelog em src/version.py (CHANGELOG list)
      2. Execute:  .\_release.ps1 -Version "X.Y.Z"
      3. O script cuida do resto: atualiza todos os arquivos, builda e publica.

    Arquivos atualizados automaticamente:
      - src/version.py  → APP_VERSION
      - version.json    → version, date, download_url, changelog
      - setup.iss       → AppVersion, OutputBaseFilename
      - plugin/*/PluginInfo.json  → sincronizado a partir de plugin_version.txt
        (versões dos plugins são independentes; NÃO sobrescreve com APP_VERSION)

    Gate fail-closed (PRIMEIRO passo, e de novo antes do commit e antes do push):
      - scripts/check_release_gates.py (continuidade, segredos, integridade de testes,
        evidência de changelog, baseline estática + strict-zero, suíte integral isolada,
        builds de plugin, manifesto). Qualquer evidência ausente bloqueia.

    Gates obrigatórios (falham o release se em falta):
      - Entrada CHANGELOG em src/version.py para a versão do app
      - Plugins oficiais (CustomShop, CustomDinoDeliver, ArkPlayer, ArkEventHunt, EngramLevel, FazendaRecursos, StructureLimits, Moderation, ChatArkland):
        se o código C++ mudou desde o último bump, exige plugin_version.txt maior
        + secção no plugin/*/CHANGELOG.md (scripts/check_plugin_release_gate.py)

.PARAMETER Version
    Versão a publicar no formato X.Y.Z (ex: "1.2.2")

.EXAMPLE
    .\_release.ps1 -Version "1.2.2"

.EXAMPLE
    .\_release.ps1 -Version "1.12.43" -PrepareOnly
    Prepara metadados, changelog, executaveis e instalador sem commit/push/publicacao.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$Version,
    [switch]$PrepareOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$python = Join-Path $root ".python-full\python.exe"
if (-not (Test-Path $python)) {
    $python = Join-Path $root ".python-full\Scripts\python.exe"
}
if (-not (Test-Path $python)) {
    $python = Join-Path $root ".venv\Scripts\python.exe"
}
if (-not (Test-Path $python)) {
    $python = (Get-Command python -ErrorAction Stop).Source
}
$utf8NoBOM = New-Object System.Text.UTF8Encoding $false

function Write-Step($n, $total, $text) {
    Write-Host ""
    Write-Host "[$n/$total] $text" -ForegroundColor Cyan
}
function Write-Ok($text)   { Write-Host "      OK  $text" -ForegroundColor Green }
function Write-Fail($text) {
    Write-Host ""
    Write-Host "  ERRO: $text" -ForegroundColor Red
    exit 1
}

# ─────────────────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "============================================================" -ForegroundColor Yellow
Write-Host "  ARKLAND Release Script  —  v$Version" -ForegroundColor Yellow
Write-Host "============================================================" -ForegroundColor Yellow

# ── 0) Formato da versão ──────────────────────────────────────────────────────
if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    Write-Fail "Formato inválido: '$Version'. Use X.Y.Z (ex: 1.2.2)"
}

# ── 0a) Gates de release fail-closed (PRIMEIRO passo obrigatório) ─────────────
# Orquestrador: continuidade, segredos, integridade de testes, evidência de changelog,
# baseline estática, suíte integral isolada. Ausência de evidência => bloqueia.
# Em modo prepare, strict-zero/build/manifesto são PENDENTES (bloqueiam no modo release,
# executado antes do push). Ver docs/audits/RELEASE_GATES.md.
Write-Step 0 7 "Gates de release (orquestrador fail-closed, modo prepare)..."
New-Item -ItemType Directory -Force -Path (Join-Path $root ".local\release") | Out-Null
& $python (Join-Path $root "scripts\check_release_gates.py") --mode prepare --state-out (Join-Path $root ".local\release\gates_state.json")
if ($LASTEXITCODE -ne 0) {
    Write-Fail "Gates de release falharam (fail-closed): nenhuma alteracao, commit, push ou tag foi feito. Veja docs\audits\RELEASE_GATES.md."
}
Write-Ok "Gates anteriores ao build passaram (isto NAO autoriza publicar)"

# ── 0b) Gate de versão dos plugins (código alterado ⇒ bump + CHANGELOG) ───────
Write-Step 0 7 "Validando versoes dos plugins (incluindo FazendaRecursos, StructureLimits, Moderation e ChatArkland)..."
& $python (Join-Path $root "scripts\check_plugin_release_gate.py")
if ($LASTEXITCODE -ne 0) {
    Write-Fail "Gate de plugins falhou. Bumpe plugin_version.txt + plugin/*/CHANGELOG.md e sincronize com scripts\sync_plugin_versions.py antes de continuar."
}
Write-Ok "Plugins alinhados (versao + CHANGELOG + PluginInfo)"

# ── 1) Validar changelog em src/version.py ───────────────────────────────────
Write-Step 1 7 "Validando src/version.py..."

$versionPyPath = Join-Path $root "src\version.py"
$versionPyRaw  = [System.IO.File]::ReadAllText($versionPyPath, [System.Text.Encoding]::UTF8)

if ($versionPyRaw -notmatch ('"version"\s*:\s*"' + [regex]::Escape($Version) + '"')) {
    Write-Fail "src\version.py nao tem uma entrada de CHANGELOG para v$Version.`n`n  Adicione o bloco abaixo ao inicio da lista CHANGELOG antes de rodar este script:`n`n  {`n      `"version`": `"$Version`",`n      `"date`": `"$(Get-Date -Format 'yyyy-MM-dd')`",`n      `"changes`": [`n          `"Descreva as mudancas aqui.`",`n      ],`n  },"
}
Write-Ok "Entrada de changelog encontrada para v$Version"

# Changelog e metadados sao lidos/gravados diretamente pelo Python em UTF-8.

# ── 3) Atualizar APP_VERSION em src/version.py ───────────────────────────────
Write-Step 2 7 "Atualizando arquivos de versao..."

$newPy = $versionPyRaw -replace 'APP_VERSION\s*:\s*str\s*=\s*"[^"]+"', "APP_VERSION: str = `"$Version`""
[System.IO.File]::WriteAllText($versionPyPath, $newPy, $utf8NoBOM)
Write-Ok "src\version.py  →  APP_VERSION = `"$Version`""

# ── 4) Atualizar version.json ─────────────────────────────────────────────────
$downloadUrl = "https://github.com/SrLuther/ARKLAND-Multi/releases/download/v$Version/ARKLAND-Multi-Setup-v$Version.exe"
$date = Get-Date -Format "yyyy-MM-dd"
# Gera version.json no Python para nao passar acentos por stdout/ConvertFrom-Json
# do Windows PowerShell, que pode substitui-los por '?'.
$versionJsonScript = @"
import ast, json
from pathlib import Path

source = Path('src/version.py').read_text(encoding='utf-8-sig')
tree = ast.parse(source)
entries = None
for node in tree.body:
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == 'CHANGELOG':
        entries = ast.literal_eval(node.value)
        break
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'CHANGELOG' for t in node.targets):
        entries = ast.literal_eval(node.value)
        break
entry = next((item for item in entries or [] if item.get('version') == '$Version'), None)
if entry is None:
    raise SystemExit('CHANGELOG entry not found')
payload = {'version': '$Version', 'date': '$date', 'download_url': '$downloadUrl', 'changelog': entry.get('changes', [])}
Path('version.json').write_text(json.dumps(payload, ensure_ascii=False, indent=4) + chr(10), encoding='utf-8')
print('version.json written as UTF-8')
"@
& $python -c $versionJsonScript
if ($LASTEXITCODE -ne 0) { Write-Fail "version.json generation failed" }
Write-Ok "version.json    →  version = `"$Version`""

# ── 5) Atualizar setup.iss ────────────────────────────────────────────────────
$issPath = Join-Path $root "setup.iss"
$iss = [System.IO.File]::ReadAllText($issPath, [System.Text.Encoding]::UTF8)
$expectedInstallerBase = "ARKLAND-Multi-Setup-v$Version"
if ($iss -match '#define ReleaseVersion') {
    $iss = $iss -replace '#define ReleaseVersion "[^"]+"', "#define ReleaseVersion `"$Version`""
} else {
    $iss = $iss -replace 'AppVersion=[\d.]+', "AppVersion=$Version"
    $iss = $iss -replace 'OutputBaseFilename=ARKLAND-Multi-Setup-v[\d.]+', "OutputBaseFilename=$expectedInstallerBase"
}
[System.IO.File]::WriteAllText($issPath, $iss, $utf8NoBOM)
$issCheck = [System.IO.File]::ReadAllText($issPath, [System.Text.Encoding]::UTF8)
if ($issCheck -match '#define ReleaseVersion') {
    if ($issCheck -notmatch ('#define ReleaseVersion "' + [regex]::Escape($Version) + '"')) {
        Write-Fail "setup.iss: ReleaseVersion nao foi atualizado para $Version"
    }
    if ($issCheck -notmatch [regex]::Escape('OutputBaseFilename=ARKLAND-Multi-Setup-v{#ReleaseVersion}')) {
        Write-Fail "setup.iss: OutputBaseFilename deve usar ARKLAND-Multi-Setup-v{#ReleaseVersion}"
    }
} elseif ($issCheck -notmatch [regex]::Escape("OutputBaseFilename=$expectedInstallerBase")) {
    Write-Fail "setup.iss: OutputBaseFilename nao foi atualizado para $expectedInstallerBase"
}
Write-Ok "setup.iss       ->  AppVersion + OutputBaseFilename = $Version"

# BUILD_DATE em src/version.py
$newPy = $newPy -replace 'BUILD_DATE\s*:\s*str\s*=\s*"[^"]+"', "BUILD_DATE: str = `"$date`""
[System.IO.File]::WriteAllText($versionPyPath, $newPy, $utf8NoBOM)
Write-Ok "src\version.py  →  BUILD_DATE = $date"

# PluginInfo.json sincronizado a partir de plugin_version.txt (sem --from-app)
& $python (Join-Path $root "scripts\sync_plugin_versions.py") --all
if ($LASTEXITCODE -ne 0) { Write-Fail "scripts\sync_plugin_versions.py --all falhou" }
Write-Ok "PluginInfo.json  →  sincronizado com plugin_version.txt (plugins oficiais)"

# CHANGELOG.md gerado a partir de version.py
& $python (Join-Path $root "scripts\sync_changelog_md.py") --render-only
if ($LASTEXITCODE -ne 0) { Write-Fail "scripts\sync_changelog_md.py falhou" }
Write-Ok "CHANGELOG.md    →  sincronizado com src\version.py"

# ── 6) Build ──────────────────────────────────────────────────────────────────
Write-Step 3 7 "Rodando build.bat..."
Push-Location $root
# Evita recompilar DLLs de plugins sem alterações nos seus fontes. O build manual
# continua compilando todos por padrão; este filtro só é usado no release.
$pluginBuildPaths = [ordered]@{
    CustomShop = "plugin/CustomShop/src"
    CustomDinoDeliver = "plugin/CustomDinoDeliver/src"
    ArkPlayer = "plugin/ArkPlayer/src"
    ArkEventHunt = "plugin/ArkEventHunt/src"
    EngramLevel = "plugin/EngramLevel/src"
    FazendaRecursos = "plugin/FazendaRecursos/src"
    Moderation = "plugin/Moderation/src"
    ChatArkland = "plugin/ChatArkland/src"
    StructureLimits = "plugin/StructureLimits"
}
$pluginsToBuild = New-Object System.Collections.Generic.List[string]
foreach ($pluginName in $pluginBuildPaths.Keys) {
    $sourceRoot = $pluginBuildPaths[$pluginName]
    $dllPath = Join-Path $root "plugin\$pluginName\bin\$pluginName.dll"
    $missingPackageBinary = -not (Test-Path -LiteralPath $dllPath)
    if ($pluginName -eq "StructureLimits" -and
        -not (Test-Path -LiteralPath (Join-Path $root "plugin\StructureLimits\bin\ARKLAND-OwnerIndexer.exe"))) {
        $missingPackageBinary = $true
    }
    $changed = @(cmd.exe /d /c "git diff --name-only HEAD -- $sourceRoot 2>nul")
    if ($LASTEXITCODE -ne 0) { Write-Fail "Falha ao verificar fontes de $pluginName" }
    $changed += @(cmd.exe /d /c "git ls-files --others --exclude-standard -- $sourceRoot 2>nul")
    if ($LASTEXITCODE -ne 0) { Write-Fail "Falha ao verificar fontes novas de $pluginName" }
    if ($missingPackageBinary -or ($changed | Where-Object { $_ -match '\.(cpp|c|h|hpp|cc|cxx)$' -or $_ -match '/CMakeLists\.txt$' -or ($pluginName -eq "StructureLimits" -and $_ -match '\.(py|spec|bat)$') })) {
        $pluginsToBuild.Add($pluginName)
    }
}
$oldBuildPluginList = $env:BUILD_PLUGIN_LIST
$env:BUILD_PLUGIN_LIST = if ($pluginsToBuild.Count) { $pluginsToBuild -join "," } else { "none" }
Write-Host "      Plugins recompilados nesta versao: $($env:BUILD_PLUGIN_LIST)"
# 2>&1 faz o merge de stderr→stdout no nível do cmd, evitando NativeCommandError
# quando $ErrorActionPreference = Stop e o script está num pipeline (Tee-Object).
$buildStartedAtUtc = [DateTime]::UtcNow
cmd /c "`"$root\\build.bat`" 2>&1"
$buildExit = $LASTEXITCODE
if ($null -eq $oldBuildPluginList) { Remove-Item Env:BUILD_PLUGIN_LIST -ErrorAction SilentlyContinue } else { $env:BUILD_PLUGIN_LIST = $oldBuildPluginList }
Pop-Location
if ($buildExit -ne 0) { Write-Fail "build.bat falhou (exit $buildExit)" }

$installer = Join-Path $root "installer\ARKLAND-Multi-Setup-v$Version.exe"
if (-not (Test-Path $installer)) { Write-Fail "Installer nao encontrado apos build: $installer" }
if ((Get-Item -LiteralPath $installer).LastWriteTimeUtc -lt $buildStartedAtUtc) {
    Write-Fail "O instalador nao foi gerado nesta compilacao; nao reutilize um arquivo antigo."
}
Write-Ok "Installer: $installer  ($([Math]::Round((Get-Item $installer).Length/1MB,1)) MB)"

# Gate duro: limites ampliados para novas dependencias/modelos, mantendo margem contra
# inclusao acidental dos assets raw/demo (historicamente gerou installer de ~427 MB).
$installerMb = [Math]::Round((Get-Item $installer).Length / 1MB, 1)
$webStoreExe = Join-Path $root "dist\ARKLAND-WebStore.exe"
if (Test-Path $webStoreExe) {
    $wsMb = [Math]::Round((Get-Item $webStoreExe).Length / 1MB, 1)
    Write-Ok "WebStore.exe: $wsMb MB"
    if ($wsMb -gt 120) {
        Write-Fail "ARKLAND-WebStore.exe com $wsMb MB (limite 120 MB). Verifique ARKLAND-WebStore.spec - NAO publicar."
    }
}
if ($installerMb -gt 200) {
    Write-Fail "Installer com $installerMb MB (>200 MB). Possivel inclusao excessiva de dependencias/assets - NAO publicar. Corrija ARKLAND-WebStore.spec e rebuild."
}
Write-Ok "Size gate OK ($installerMb MB <= 200 MB)"

if ($PrepareOnly) {
    & $python (Join-Path $root "scripts\sync_changelog_md.py") --render-only
    if ($LASTEXITCODE -ne 0) { Write-Fail "Falha ao preparar CHANGELOG.md" }
    Write-Ok "v$Version preparada: $installer"
    Write-Host "Metadados e instalador prontos. Nenhum commit, push ou publicacao executado." -ForegroundColor Cyan
    exit 0
}

# ── 7) Git commit + push ──────────────────────────────────────────────────────
Write-Step 4 7 "Commitando alteracoes..."
# O release deve commitar apenas os arquivos previamente revisados e staged.
# Nunca usar `git add -u` em um checkout compartilhado: isso incorpora toda
# alteração preexistente do usuário, inclusive fora do escopo desta release.
# Redirect stderr→stdout: git CRLF warnings viram NativeCommandError com
# $ErrorActionPreference=Stop / StrictMode e abortam o release a meio.
$gitErrorActionPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
# Fontes novas da reestruturação não aparecem em `git add -u`; liste-as
# explicitamente para que o código-fonte do release corresponda ao executável.
$releaseNewFiles = @(
    ".gitmodules",
    "plugin/ArklandPluginDebug.h",
    "docs/ARKLAND_AUDITORIA_TECNICA_COMPLETA_2026-10-28.md",
    "docs/ESCOPO_RELEASE_1.11.0.md",
    "docs/FAZENDA_RECURSOS_VISAO_E_REQUISITOS.md",
    "docs/FAZENDA_WEBSTORE_API.md",
    "docs/PROJETO_MASCOTE_AJUDA.md",
    "plugin/FazendaRecursos/CHANGELOG.md",
    "plugin/FazendaRecursos/src/FarmSync.cpp",
    "plugin/FazendaRecursos/src/FarmSync.h",
    "plugin/FazendaRecursos/src/plugin_version.h",
    "plugin/FazendaRecursos/bin/libmysql.dll",
    "plugin/FazendaRecursos/bin/z.dll",
    "plugin/Moderation/CHANGELOG.md",
    "plugin/Moderation/README.md",
    "plugin/Moderation/build_cl.bat",
    "plugin/Moderation/configs/config.json",
    "plugin/Moderation/configs/PluginInfo.json",
    "plugin/Moderation/plugin_version.txt",
    "plugin/Moderation/src/Collection.cpp",
    "plugin/Moderation/src/ItemAttributes.cpp",
    "plugin/Moderation/src/ItemManager.cpp",
    "plugin/Moderation/src/Main.cpp",
    "plugin/Moderation/src/Moderation.h",
    "plugin/Moderation/src/Transport.cpp",
    "plugin/Moderation/src/plugin_version.h",
    "plugin/Moderation/bin/Moderation.dll",
    "plugin/Moderation/bin/PluginInfo.json",
    "plugin/ChatArkland/CHANGELOG.md",
    "plugin/ChatArkland/README.md",
    "plugin/ChatArkland/CMakeLists.txt",
    "plugin/ChatArkland/build_cl.bat",
    "plugin/ChatArkland/package.py",
    "plugin/ChatArkland/generate_assets.py",
    "plugin/ChatArkland/migrations/001_down.sql",
    "plugin/ChatArkland/migrations/001_up_mysql.sql",
    "plugin/ChatArkland/migrations/001_up_sqlite.sql",
    "plugin/ChatArkland/migrations/002_monitor_unicode_mysql.sql",
    "plugin/ChatArkland/migrations/003_instance_session_ledger_mysql.sql",
    "plugin/ChatArkland/migrations/004_discord_channel_sources_mysql.sql",
    "plugin/ChatArkland/migrations/004_discord_channel_sources_sqlite.sql",
    "plugin/ChatArkland/configs/config.json",
    "plugin/ChatArkland/configs/PluginInfo.json",
    "plugin/ChatArkland/plugin_version.txt",
    "plugin/ChatArkland/src/ChatCore.cpp",
    "plugin/ChatArkland/src/ChatCore.h",
    "plugin/ChatArkland/src/ChatDefaults.h",
    "plugin/ChatArkland/src/ChatEmojis.h",
    "plugin/ChatArkland/src/ChatTransport.cpp",
    "plugin/ChatArkland/src/ChatTransport.h",
    "plugin/ChatArkland/src/Main.cpp",
    "plugin/ChatArkland/src/plugin_version.h",
    "plugin/ChatArkland/tests/core_tests.cpp",
    "plugin/ChatArkland/bin/ChatArkland.dll",
    "plugin/ChatArkland/bin/PluginInfo.json",
    "plugin/ChatArkland/bin/config.json",
    "plugin/arkshop_web/chat_arkland_config.py",
    "plugin/arkshop_web/chat_arkland_discord.py",
    "plugin/arkshop_web/chat_arkland_emojis.py",
    "plugin/arkshop_web/chat_arkland_mirrors.py",
    "plugin/arkshop_web/chat_arkland_online.py",
    "plugin/arkshop_web/chat_arkland_online_metrics.py",
    "plugin/arkshop_web/chat_arkland_routes.py",
    "plugin/arkshop_web/chat_arkland_service.py",
    "plugin/arkshop_web/static/chat-arkland.css",
    "plugin/arkshop_web/static/chat-arkland.js",
    "plugin/arkshop_web/tests/test_group_a_contracts.py",
    "plugin/arkshop_web/tests/test_chat_schema_readiness.py",
    "tests/test_chatarkland_deploy.py",
    "scripts/run_plugin_build.ps1",
    "docs/CHAT_ARKLAND/INSTALACAO_E_MIGRACAO.md",
    "docs/CHAT_ARKLAND/TESTES.md",
    "AGENTS.md",
    "docs/ARKLAND_MULTI_AGENT_WORKFLOW.md",
    "plugin/CustomDinoDeliver/configs/config.json",
    "docs/CHAT_ARKLAND",
    "plugin/arkshop_web/MODERATION.md",
    "plugin/arkshop_web/moderation_cooldown.py",
    "plugin/arkshop_web/moderation_preview.py",
    "plugin/arkshop_web/moderation_routes.py",
    "plugin/arkshop_web/moderation_service.py",
    "plugin/arkshop_web/static/moderation.css",
    "plugin/arkshop_web/static/moderation.js",
    "plugin/arkshop_web/tests/test_moderation.py",
    "tests/test_moderation_deploy.py",
    "docs/PROJETO_MODERATION_ITEM_MANAGER.md",
    "docs/PROJETO_MODERATION_NOTIFICACOES_TRIBOS.md",
    "plugin/arkshop_web/migrations/fazenda_mysql.sql",
    "src/asm_engine/ini_document.py",
    "src/asm_engine/level_progression.py",
    "src/data/ark_ase_server_cli_catalog.json",
    "src/data/ark_ase_server_ini_catalog.json",
    "src/ini_sync.py",
    "src/plugin_auto_update.py",
    "src/ui/level_progression_editor.py",
    "src/ui/server_cli_catalog.py",
    "src/ui/server_ini_catalog.py",
    "plugin/arkshop_web/discord_engagement_routes.py",
    "plugin/arkshop_web/player_monitoring_routes.py",
    "plugin/arkshop_web/tests/test_player_monitoring_routes.py",
    "plugin/arkshop_web/tests/test_site_version_statusbar.py",
    "plugin/arkshop_web/tests/test_support_mascot.py",
    "plugin/arkshop_web/static/arkland-help-cat-v1.png",
    "plugin/arkshop_web/translation_usage.py",
    "plugin/CustomShop/src/ShopPlayerMonitor.cpp",
    "plugin/CustomShop/src/ShopPlayerMonitor.h",
    "scripts/publish_github_release.py",
    "src/plugin_auto_update.py",
    "plugin/arkshop_web/static/betland.jpg",
    "plugin/arkshop_web/static/catalogo.png",
    "plugin/arkshop_web/static/sugestao.png",
    "plugin/arkshop_web/static/votacoes.png",
    "plugin/arkshop_web/tests/test_site_version_statusbar.py",
    "src/discord_bot/activity_rewards.py",
    "src/ssh_access/__init__.py",
    "src/ssh_access/models.py",
    "src/ssh_access/profile_store.py",
    "src/ssh_access/credential_vault.py",
    "src/ssh_access/host_keys.py",
    "src/ssh_access/service.py",
    "src/ssh_access/diagnostics.py",
    "src/ssh_access/openssh_config.py",
    "src/ssh_access/terminal_view.py",
    "src/pages/ssh_panel.py",
    "tests/test_ssh_access.py",
    "tests/test_ssh_terminal_view.py",
    "tests/test_ark_ini_config_only_writer.py",
    "tests/test_asm_ini_lossless_writer.py",
    "tests/test_ini_document.py",
    "tests/test_ini_sync.py",
    "tests/test_level_progression_models.py",
    "tests/test_server_ini_catalog.py",
    "tests/test_update_ark_ase_config_catalog.py",
    "tools/update_ark_ase_config_catalog.py",
    "docs/TEK_COMPATIBILITY_MATRIX.json",
    "docs/TEK_PROFILE_MIGRATION_PREVIEW.md",
    "src/asm_engine/asm_change_history.py",
    "src/asm_ui/asm_change_history.py",
    "src/diagnostics/tek_migration_preview.py",
    "src/ini_write_safety.py",
    "tests/test_asm_change_history.py",
    "tests/test_asm_mod_ini_configs.py",
    "tests/test_ini_manual_edit_safety.py",
    "tests/test_ini_save_reconciliation.py",
    "tests/test_installer_persistence_safety.py",
    "tests/test_tek_battlemetrics.py",
    "tests/test_tek_migration_preview.py",
    "tools/tek_safe_startup_smoke.py",
    "docs/VALIDACAO_PRODUCAO_RC_1.12.4.md",
    "docs/ARK_ADMIN_COMMANDS.md",
    "plugin/arkshop_web/static/ark_admin_commands.json",
    "plugin/arkshop_web/static/command-center.css",
    "plugin/arkshop_web/static/command-center.js",
    "plugin/arkshop_web/tests/test_command_center_catalog.py",
    "docs/LUMO_CENTRAL_COMUNICACAO.md",
    "docs/LUMO_2.0.md",
    "docs/CENTRAL_STATUS_SISTEMAS.md",
    "plugin/arkshop_web/system_status_center.py",
    "plugin/arkshop_web/static/system-status-center.css",
    "plugin/arkshop_web/static/system-status-center.js",
    "plugin/arkshop_web/tests/test_system_status_center.py",
    "plugin/arkshop_web/lumo_routes.py",
    "plugin/arkshop_web/lumo_assistant.py",
    "plugin/arkshop_web/lumo_gateway.py",
    "plugin/arkshop_web/lumo_assets.py",
    "plugin/arkshop_web/static/lumo.css",
    "plugin/arkshop_web/static/lumo.js",
    "plugin/arkshop_web/static/lumo-avatar.png",
    "plugin/arkshop_web/tests/test_lumo_routes.py",
    "plugin/arkshop_web/tests/test_lumo_assistant.py",
    "plugin/arkshop_web/tests/test_lumo_assets.py",
    "plugin/StructureLimits/CMakeLists.txt",
    "plugin/StructureLimits/CHANGELOG.md",
    "plugin/StructureLimits/README.md",
    "plugin/StructureLimits/build_core_tests.bat",
    "plugin/StructureLimits/build_plugin_probe.bat",
    "plugin/StructureLimits/configs/config.json.example",
    "plugin/StructureLimits/configs/PluginInfo.json",
    "plugin/StructureLimits/migrations/001_structure_limits.sql",
    "plugin/StructureLimits/plugin_version.txt",
    "plugin/StructureLimits/src/DurableOutbox.cpp",
    "plugin/StructureLimits/src/DurableOutbox.h",
    "plugin/StructureLimits/src/LocalSnapshotStore.cpp",
    "plugin/StructureLimits/src/LocalSnapshotStore.h",
    "plugin/StructureLimits/src/Main.cpp",
    "plugin/StructureLimits/src/OutboxSynchronizer.cpp",
    "plugin/StructureLimits/src/OutboxSynchronizer.h",
    "plugin/StructureLimits/src/StructureLimitsConfig.cpp",
    "plugin/StructureLimits/src/StructureLimitsConfig.h",
    "plugin/StructureLimits/src/StructureLimitsCore.cpp",
    "plugin/StructureLimits/src/StructureLimitsCore.h",
    "plugin/StructureLimits/tests/core_tests.cpp",
    "plugin/StructureLimits/build_cl.bat",
    "plugin/StructureLimits/OwnerIndexer.spec",
    "plugin/StructureLimits/owner_indexer.py",
    "plugin/StructureLimits/tests/test_owner_indexer.py",
    "tests/test_structurelimits_owner_bundle.py",
    "plugin/StructureLimits/src/plugin_version.h",
    "plugin/StructureLimits/src/BorrowedNativeArray.h",
    "plugin/StructureLimits/src/CooperativeBudget.h",
    "plugin/StructureLimits/tools/rcon_admin.ps1",
    "plugin/arkshop_web/structure_limits_control.py",
    "plugin/arkshop_web/structure_limits_player.py",
    "plugin/arkshop_web/tests/test_structure_limits_player.py",
    "plugin/arkshop_web/tests/structure-limits-player.test.cjs",
    "plugin/arkshop_web/tests/test_structure_limits_overrides.py",
    "plugin/arkshop_web/tests/structure-limits-overrides.test.cjs",
    "plugin/arkshop_web/tests/structure-limits-cache.test.cjs",
    "plugin/arkshop_web/static/structure-limits-ui.js",
    "plugin/arkshop_web/static/structure-limits.css",
    "plugin/arkshop_web/vendor",
    "plugin/ChatArkland/src/plugin_version.h",
    "src/ui/server_start_menu.py",
    "docs/GUIA_RECARGA_PLUGINS_SEM_REINICIAR_MAPA.md",
    "docs/RELEASE_1.12.43.md",
    ".github/instructions/chat-arkland.instructions.md",
    ".github/instructions/server-lifecycle.instructions.md",
    "plugin/Moderation/CHANGELOG.md",
    "plugin/Moderation/README.md",
    "plugin/Moderation/build_cl.bat",
    "plugin/Moderation/configs/config.json",
    "plugin/Moderation/configs/PluginInfo.json",
    "plugin/Moderation/plugin_version.txt",
    "plugin/Moderation/src/Collection.cpp",
    "plugin/Moderation/src/ItemAttributes.cpp",
    "plugin/Moderation/src/ItemManager.cpp",
    "plugin/Moderation/src/Main.cpp",
    "plugin/Moderation/src/Moderation.h",
    "plugin/Moderation/src/Transport.cpp",
    "plugin/Moderation/src/plugin_version.h",
    "tests/test_moderation_deploy.py",
    "plugin/arkshop_web/moderation_cooldown.py",
    "plugin/arkshop_web/moderation_routes.py",
    "plugin/arkshop_web/moderation_service.py",
    "plugin/arkshop_web/static/moderation.css",
    "plugin/arkshop_web/static/moderation.js",
    "plugin/arkshop_web/tests/test_moderation.py"
)
# Restringe o stage automático às adições desta entrega. Os arquivos tracked
# devem ser revisados e staged explicitamente antes de executar o release.
$releaseNewFiles = @($releaseNewFiles | Where-Object {
    $_ -like "plugin/ChatArkland/*" -or
    $_ -like "plugin/arkshop_web/chat_arkland_*" -or
    $_ -like "plugin/arkshop_web/static/chat-arkland.*" -or
    $_ -eq "plugin/arkshop_web/tests/test_group_a_contracts.py" -or
    $_ -eq "plugin/arkshop_web/tests/test_chat_schema_readiness.py" -or
    $_ -eq "tests/test_chatarkland_deploy.py" -or
    $_ -eq "scripts/run_plugin_build.ps1" -or
    $_ -like "docs/CHAT_ARKLAND/*" -or
    $_ -eq "AGENTS.md" -or
    $_ -eq "docs/ARKLAND_MULTI_AGENT_WORKFLOW.md" -or
    $_ -eq "plugin/CustomDinoDeliver/configs/config.json"
})
# Capture Git's CRLF warnings through cmd, as above. PowerShell 7 can surface
# native stderr as NativeCommandError even when git add succeeds.
$releaseAddArgs = $releaseNewFiles -join " "
cmd.exe /d /c "git add -- $releaseAddArgs 2>&1"
if ($LASTEXITCODE -ne 0) { Write-Fail "git add de fontes novas falhou (exit $LASTEXITCODE)" }
$releaseTrackedAllowlist = @(
    "ARKLAND-Multi.spec", "CHANGELOG.md", "_release.ps1", "build.bat", "setup.iss", "version.json",
    "plugin/ArkEventHunt/bin/ArkEventHunt.dll", "plugin/ArkPlayer/bin/ArkPlayer.dll",
    "plugin/CustomDinoDeliver/bin/CustomDinoDeliver.dll", "plugin/CustomShop/bin/CustomShop.dll",
    "plugin/EngramLevel/bin/EngramLevel.dll", "plugin/FazendaRecursos/bin/FazendaRecursos.dll",
    "plugin/Moderation/bin/Moderation.dll", "plugin/arkshop_web/app.py",
    "plugin/arkshop_web/map_members_service.py",
    "plugin/arkshop_web/player_monitoring_routes.py",
    "plugin/arkshop_web/tests/test_player_monitoring_routes.py",
    "plugin/arkshop_web/static/index.html", "scripts/check_plugin_release_gate.py",
    "scripts/sync_plugin_versions.py", "src/pages/save_global_config_tek.py",
    "src/pages/tab_plugins.py", "src/plugin_auto_update.py", "src/plugin_versions.py",
    "src/cluster_paths.py", "src/discord_status_board.py", "src/server_visibility.py",
    "src/shop_integration.py", "src/version.py", "tests/test_asm_process_reconnect.py",
    "tests/test_cluster_network.py", "tests/test_customdino_deploy.py",
    "tests/test_discord_status_board.py", "tests/test_steam_status.py",
    "tests/test_windows_startup_preference.py"
)
$releaseAllowedStagePaths = @($releaseNewFiles + $releaseTrackedAllowlist)
$initialStagedNames = @(& git diff --cached --name-only)
$unexpectedStagedNames = @($initialStagedNames | Where-Object {
    $normalized = ([string]$_ -replace '\\', '/')
    $normalized -notin $releaseAllowedStagePaths
})
if ($unexpectedStagedNames.Count -gt 0) {
    Write-Fail ("Arquivos staged fora do manifesto desta release: " + ($unexpectedStagedNames -join ", "))
}
# catalog.json do usuário: tira do stage sem alterar o working tree.
& git reset HEAD -- plugin/CustomShop/catalog.json 2>&1
if ($LASTEXITCODE -ne 0) { Write-Fail "git reset HEAD do catalog.json falhou (exit $LASTEXITCODE)" }
& git reset HEAD -- plugin/CustomShop/ArkServerAPI 2>&1
if ($LASTEXITCODE -ne 0) { Write-Fail "git reset HEAD do ArkServerAPI falhou (exit $LASTEXITCODE)" }
$stagedNames = cmd.exe /d /c 'git diff --cached --name-only 2>&1'
$dropNames = New-Object System.Collections.Generic.List[string]
foreach ($name in @($stagedNames)) {
    $norm = ([string]$name -replace '\\', '/')
    $drop = $false
    if ($norm -like "_release_*.log" -or $norm -like "*/_release_*.log") { $drop = $true }
    if ($norm -eq "catalog.json" -or $norm -like "*/catalog.json" -or $norm -eq "catalogo.json" -or $norm -like "*/catalogo.json") { $drop = $true }
    if ($norm -eq "ig/betland.jpg") { $drop = $true }
    # Objetos e executaveis de teste do MSVC sao artefatos locais do build.
    if ($norm -like "plugin/CustomShop/obj/*") { $drop = $true }
    if ($norm -like "*.exp" -or $norm -like "*.lib") { $drop = $true }
    if ($norm -like "plugin/CustomDinoDeliver/obj/*" -or $norm -like "plugin/ArkPlayer/obj/*") { $drop = $true }
    if ($norm -like "plugin/*/obj/*") { $drop = $true }
    if ($norm -eq "plugin/CustomShop/bin/config.json") { $drop = $true }
    # Proposta comercial independente, fora do escopo funcional deste release.
    if ($norm -eq "docs/LICENCAS_PRECOS_PROPOSTA.md") { $drop = $true }
    if ($drop) { $dropNames.Add($name) }
}
if ($dropNames.Count -gt 0) {
    # Uma única chamada evita reset por arquivo, que era lenta e podia ser
    # interrompida por avisos do Git no stderr em PowerShell com EAP=Stop.
    $dropArgs = $dropNames -join " "
    cmd.exe /d /c "git reset --quiet HEAD -- $dropArgs 2>&1"
    if ($LASTEXITCODE -ne 0) { Write-Fail "nao foi possivel remover artefatos locais do stage" }
}
$catalogOut = & git diff --cached --name-only -- plugin/CustomShop/catalog.json 2>&1
$catalogHit = @($catalogOut) | Where-Object { ($_ -replace '\\', '/') -eq "plugin/CustomShop/catalog.json" }
if ($catalogHit) {
    Write-Fail "catalog.json still staged; release aborted"
}
# Gate imediatamente antes de QUALQUER commit (nada mudou nas validacoes anteriores?).
& $python (Join-Path $root "scripts\check_release_gates.py") --mode prepare --state-out (Join-Path $root ".local\release\gates_state.json")
if ($LASTEXITCODE -ne 0) { Write-Fail "Gates de release falharam antes do commit (fail-closed); nada foi commitado." }
$gitCommitOutput = & git commit -m "release: v$Version" 2>&1
if ($LASTEXITCODE -ne 0) { Write-Fail "git commit falhou (exit $LASTEXITCODE)" }
# Gate final em modo release ANTES do push: manifesto do commit recem-criado + todos os gates.
# Falha => o commit existe SOMENTE local (nada publicado); reverter com `git reset --soft HEAD~1`.
& $python (Join-Path $root "scripts\release_manifest.py") generate --out (Join-Path $root ".local\release\release_manifest.json") --test-evidence (Join-Path $root ".local\evidence\full_suite_result.json") --gates-state (Join-Path $root ".local\release\gates_state.json") --audit-report (Join-Path $root "docs\audits\ARKLAND_AUDITORIA_INTEGRIDADE_E_REGRESSOES.md")
if ($LASTEXITCODE -ne 0) { Write-Fail "Manifesto de release nao gerado (fail-closed). Commit local criado, NADA publicado." }
& $python (Join-Path $root "scripts\check_release_gates.py") --mode release
if ($LASTEXITCODE -ne 0) { Write-Fail "Gates de release (modo release) falharam: push/tag/publicacao BLOQUEADOS. Commit local criado, NADA publicado." }
$gitPushOutput = & git push origin HEAD:main 2>&1
if ($LASTEXITCODE -ne 0) { Write-Fail "git push falhou (exit $LASTEXITCODE)" }
$ErrorActionPreference = $gitErrorActionPreference
Write-Ok "Commit e push para main"

# ── 8) GitHub Release ─────────────────────────────────────────────────────────
Write-Step 5 7 "Obtendo token GitHub..."
$credLines = "protocol=https`nhost=github.com`n" | git credential fill 2>$null
$ghToken   = ($credLines | Where-Object { $_ -match "^password=" }) -replace "^password=", ""
if (-not $ghToken) { Write-Fail "Token GitHub nao encontrado no Windows Credential Manager" }
Write-Ok "Token obtido"

Write-Step 6 7 "Publicando GitHub Release v$Version..."

$versionJsonPath = Join-Path $root "version.json"
$publishScript = Join-Path $root "scripts\publish_github_release.py"
$ghOut = & $python $publishScript $ghToken $Version $installer $versionJsonPath
if ($LASTEXITCODE -ne 0) { Write-Fail "Falha ao publicar release no GitHub" }
$releaseUrl = $ghOut[0]
$assetUrl   = $ghOut[1]
Write-Ok "Release criada: $releaseUrl"
Write-Ok "Asset enviado:  $assetUrl"

# ─────────────────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  RELEASE v$Version PUBLICADA COM SUCESSO!" -ForegroundColor Green
Write-Host "  $releaseUrl" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green

