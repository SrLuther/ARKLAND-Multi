<#
.SYNOPSIS
  Gera um backup datado do historico Git (git bundle) com SHA-256 e verificacao (`git bundle verify`).

.DESCRIPTION
  Somente leitura no repositorio de origem. Cria SEMPRE uma pasta nova BK-<yyyyMMdd-HHmm>[-<Tag>] dentro de -OutRoot
  (aborta se ja existir ou se -OutRoot estiver dentro do repositorio) com:
    <repo>.bundle        todas as refs (`--all`) ou as de -Ref
    heads.txt            `git for-each-ref` (nome + SHA) no momento do backup
    MANIFEST.txt         tamanho + SHA-256 de cada arquivo e resultado do `git bundle verify`
  Sai com codigo != 0 se a criacao ou a verificacao falhar. Nada e apagado, empurrado ou reescrito.
  O bundle contem TODO o historico (inclusive segredos ja commitados): trate-o como sensivel; restrinja a ACL da pasta
  (`icacls <pasta> /inheritance:r /grant:r "$env:USERNAME:(OI)(CI)F"`) e nunca o envie a servicos externos.

.EXAMPLE
  pwsh scripts/git_bundle_backup.ps1 -OutRoot C:\Users\<voce>\ARKLAND-recovery-backups -Tag P2
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$OutRoot,
    [string]$Repo,
    [string]$Tag,
    [string[]]$Ref
)
$ErrorActionPreference = 'Stop'
$start = if ($Repo) { $Repo } else { $PSScriptRoot }
$root = ((& git -C $start rev-parse --show-toplevel) | Out-String).Trim()
if (-not $root) { throw 'Repositorio nao encontrado.' }
$rootFull = [System.IO.Path]::GetFullPath($root).TrimEnd('\', '/')
$outFull = [System.IO.Path]::GetFullPath($OutRoot).TrimEnd('\', '/')
if ($outFull.Equals($rootFull, [System.StringComparison]::OrdinalIgnoreCase) -or
    $outFull.StartsWith($rootFull + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "-OutRoot ($outFull) esta dentro do repositorio; o backup precisa ser independente da origem."
}
$name = 'BK-' + (Get-Date -Format 'yyyyMMdd-HHmm') + $(if ($Tag) { "-$Tag" } else { '' })
$dest = Join-Path $outFull $name
if (Test-Path -LiteralPath $dest) { throw "Destino ja existe (nunca sobrescrever): $dest" }
New-Item -ItemType Directory -Path $dest -Force | Out-Null

$bundle = Join-Path $dest ((Split-Path $rootFull -Leaf) + '.bundle')
[string[]]$refs = if ($Ref) { $Ref } else { @('--all') }
$ErrorActionPreference = 'Continue'
& git -C $root bundle create $bundle @refs 2>&1 | Out-Null
$createRc = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
$LASTEXITCODE = $createRc
if ($LASTEXITCODE -ne 0) { throw "git bundle create falhou (exit $LASTEXITCODE)." }
& git -C $root for-each-ref --format='%(objectname) %(refname)' | Set-Content -LiteralPath (Join-Path $dest 'heads.txt') -Encoding ascii

$ErrorActionPreference = 'Continue'  # git escreve o resultado do verify em stderr
$verifyOut = (& git -C $root bundle verify $bundle 2>&1 | ForEach-Object { "$_" } | Out-String).Trim()
$verifyOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = 'Stop'
$lines = @("ARKLAND git bundle backup $name", "bundle verify: $(if ($verifyOk) { 'OK' } else { 'FALHOU' })", $verifyOut, '')
foreach ($f in Get-ChildItem -LiteralPath $dest -File | Where-Object { $_.Name -ne 'MANIFEST.txt' }) {
    $h = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $lines += ('{0}  {1}  {2} bytes' -f $h, $f.Name, $f.Length)
}
$lines | Set-Content -LiteralPath (Join-Path $dest 'MANIFEST.txt') -Encoding utf8
if (-not $verifyOk) { Write-Error "git bundle verify FALHOU: $verifyOut"; exit 3 }
Write-Host "Backup criado e verificado: $dest"
exit 0
