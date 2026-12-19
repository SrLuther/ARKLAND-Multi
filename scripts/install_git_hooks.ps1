<#
.SYNOPSIS
  Ativa os hooks versionados (.githooks) NESTE repositorio local.

.DESCRIPTION
  Executa apenas `git config --local core.hooksPath .githooks`. Nada remoto,
  nada global. Use -Uninstall para remover a configuracao (git config --unset).

  AVISO: hook local NAO e protecao suficiente contra sobrescrita remota
  (contornavel com --no-verify; nao protege outras maquinas). Ver
  docs/audits/GITHUB_MAIN_PROTECTION_PROPOSAL.md.
#>
[CmdletBinding()]
param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$root = (& git -C $PSScriptRoot rev-parse --show-toplevel).Trim()
if (-not $root) { throw 'Nao foi possivel localizar a raiz do repositorio.' }
if (-not (Test-Path (Join-Path $root '.githooks/pre-push'))) { throw '.githooks/pre-push ausente.' }

if ($Uninstall) {
    & git -C $root config --local --unset core.hooksPath
    Write-Host 'core.hooksPath removido (local).'
} else {
    & git -C $root config --local core.hooksPath .githooks
    Write-Host 'core.hooksPath=.githooks configurado (somente este repositorio).'
    Write-Host 'Lembrete: o hook nao substitui protecao de branch no GitHub.'
}
