param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[A-Za-z0-9_-]+$')]
    [string]$PluginName,

    [Parameter(Mandatory = $true)]
    [string]$BuildScript
)

$ErrorActionPreference = 'Stop'
$resolvedBuildScript = (Resolve-Path -LiteralPath $BuildScript).Path
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$logDirectory = Join-Path $repositoryRoot '.local\build-logs'
$lockDirectory = Join-Path $repositoryRoot '.local\build-locks'
New-Item -ItemType Directory -Path $logDirectory, $lockDirectory -Force | Out-Null

$timestamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$logPath = Join-Path $logDirectory "$PluginName-$timestamp.log"
$resultPath = Join-Path $logDirectory "$PluginName-$timestamp.result.json"
$lockPath = Join-Path $lockDirectory "$PluginName.lock"
$globalLockPath = Join-Path $lockDirectory '_global-cpp-build.lock'
$globalLockStream = $null

$lockStream = $null
$process = $null
$startedAt = Get-Date
$exitCode = 1
try {
    try {
        $lockStream = [System.IO.File]::Open(
            $lockPath,
            [System.IO.FileMode]::OpenOrCreate,
            [System.IO.FileAccess]::ReadWrite,
            [System.IO.FileShare]::None
        )
    }
    catch [System.IO.IOException] {
        throw "Já existe uma compilação ativa para $PluginName; nenhum segundo processo foi iniciado."
    }

    # Trava global (PLG-15): builds C++ do ARKLAND são seriais, mesmo entre plugins distintos.
    try {
        $globalLockStream = [System.IO.File]::Open(
            $globalLockPath,
            [System.IO.FileMode]::OpenOrCreate,
            [System.IO.FileAccess]::ReadWrite,
            [System.IO.FileShare]::None
        )
    }
    catch [System.IO.IOException] {
        throw "Já existe outra compilação C++ ativa (trava global); $PluginName não foi iniciado."
    }

    $lockStream.SetLength(0)
    $lockText = "controller_pid=$PID`nbuild_script=$resolvedBuildScript`nstarted=$($startedAt.ToString('o'))`n"
    $lockBytes = [System.Text.Encoding]::UTF8.GetBytes($lockText)
    $lockStream.Write($lockBytes, 0, $lockBytes.Length)
    $lockStream.Flush()

    $arguments = '/d /c call "' + $resolvedBuildScript + '" > "' + $logPath + '" 2>&1'
    $process = Start-Process -FilePath $env:ComSpec `
        -ArgumentList $arguments `
        -WorkingDirectory (Split-Path -Parent $resolvedBuildScript) `
        -PassThru -WindowStyle Hidden

    Write-Host "[$PluginName] iniciado: PID $($process.Id); log: $logPath"
    while (-not $process.WaitForExit(15000)) {
        $process.Refresh()
        $elapsed = [Math]::Round(((Get-Date) - $startedAt).TotalSeconds)
        $lastWrite = if (Test-Path -LiteralPath $logPath) {
            (Get-Item -LiteralPath $logPath).LastWriteTime.ToString('HH:mm:ss')
        } else {
            'aguardando saída'
        }
        Write-Host "[$PluginName] compilação em andamento; PID $($process.Id), ${elapsed}s, última gravação $lastWrite"
    }
    $process.WaitForExit()
    $exitCode = $process.ExitCode
}
catch {
    [System.IO.File]::AppendAllText(
        $logPath,
        "`r`nBUILD RUNNER ERROR: $($_.Exception.Message)`r`n",
        [System.Text.Encoding]::UTF8
    )
    Write-Error $_
}
finally {
    $finishedAt = Get-Date
    $result = [ordered]@{
        plugin = $PluginName
        build_script = $resolvedBuildScript
        controller_pid = $PID
        build_pid = if ($process) { $process.Id } else { $null }
        started_at = $startedAt.ToString('o')
        finished_at = $finishedAt.ToString('o')
        elapsed_seconds = [Math]::Round(($finishedAt - $startedAt).TotalSeconds, 2)
        exit_code = $exitCode
        log = $logPath
    }
    [System.IO.File]::WriteAllText(
        $resultPath,
        ($result | ConvertTo-Json -Depth 4),
        [System.Text.UTF8Encoding]::new($false)
    )
    if ($globalLockStream) {
        $globalLockStream.Dispose()
    }
    if ($lockStream) {
        $lockStream.Dispose()
    }
    Write-Host "[$PluginName] concluído: exit code $exitCode; resultado: $resultPath"
}

exit $exitCode
