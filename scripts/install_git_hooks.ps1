<#
.SYNOPSIS
  Ativa os hooks versionados (.githooks) NESTE repositorio local (idempotente e nao destrutivo).

.DESCRIPTION
  Unica acao: `git config --local core.hooksPath .githooks`. Nada remoto, nada global.
  - Idempotente: se ja estiver configurado com '.githooks', nao altera nada.
  - Nao sobrescreve: se core.hooksPath (local) ja aponta para OUTRO diretorio, aborta
    (exit 2) sem alterar; so substitui com -Force (o valor anterior e impresso para reversao).
  - Avisa (sem apagar) quando existe .git/hooks/pre-push proprio, que passara a ser ignorado
    enquanto core.hooksPath estiver ativo.
  - -Uninstall remove a configuracao SOMENTE se o valor for '.githooks'.
  - -Repo permite apontar para um repositorio especifico (padrao: o repositorio deste script).

  AVISO: hook local NAO protege contra sobrescrita remota (contornavel com
  `git push --no-verify`; nao protege outras maquinas/clones/interface web).
  A protecao efetiva depende de regras no GitHub; ver
  docs/audits/GITHUB_MAIN_PROTECTION_PROPOSAL.md. Nada foi alterado no remoto.
#>
[CmdletBinding()]
param(
    [switch]$Uninstall,
    [switch]$Force,
    [string]$Repo
)

$ErrorActionPreference = 'Stop'
$start = if ($Repo) { $Repo } else { $PSScriptRoot }
$root = ((& git -C $start rev-parse --show-toplevel) | Out-String).Trim()
if (-not $root) { throw 'Nao foi possivel localizar a raiz do repositorio.' }
if (-not (Test-Path (Join-Path $root '.githooks/pre-push'))) { throw '.githooks/pre-push ausente.' }

$current = ((& git -C $root config --local --get core.hooksPath) | Out-String).Trim()

if ($Uninstall) {
    if ($current -eq '.githooks') {
        & git -C $root config --local --unset core.hooksPath
        Write-Host 'core.hooksPath removido (local).'
    } elseif ($current) {
        Write-Host "core.hooksPath='$current' nao e '.githooks'; nada alterado."
    } else {
        Write-Host 'core.hooksPath nao estava configurado; nada alterado.'
    }
    exit 0
}

if ($current -eq '.githooks') {
    Write-Host 'core.hooksPath ja e .githooks; nada a fazer (idempotente).'
} elseif ($current -and -not $Force) {
    Write-Host "ABORTADO: core.hooksPath ja esta definido como '$current'. Nada foi alterado. Use -Force para substituir (guarde o valor para reverter)."
    exit 2
} else {
    if ($current) { Write-Host "Substituindo core.hooksPath '$current' (-Force). Para reverter: git config --local core.hooksPath '$current'" }
    & git -C $root config --local core.hooksPath .githooks
    Write-Host 'core.hooksPath=.githooks configurado (somente este repositorio).'
}

# diretorio padrao de hooks (rev-parse --git-path hooks seguiria core.hooksPath, por isso usa-se git-common-dir)
$common = ((& git -C $root rev-parse --git-common-dir) | Out-String).Trim()
if (-not [System.IO.Path]::IsPathRooted($common)) { $common = Join-Path $root $common }
$gitHooks = Join-Path $common 'hooks'
if (Test-Path (Join-Path $gitHooks 'pre-push')) {
    Write-Warning "Existe '$gitHooks/pre-push' proprio; ele fica IGNORADO enquanto core.hooksPath=.githooks. Nada foi apagado."
}
Write-Host 'Lembrete: o hook local nao substitui protecao de branch no GitHub.'
exit 0
