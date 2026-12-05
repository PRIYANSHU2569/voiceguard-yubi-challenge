$ErrorActionPreference = 'Stop'
$repoRoot = $PSScriptRoot
$python = Join-Path $repoRoot 'backend\venv\Scripts\python.exe'
$vite = Join-Path $repoRoot 'frontend\node_modules\.bin\vite.cmd'
$smokeTest = Join-Path $repoRoot 'scripts\demo_smoke_test.py'
$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

function Invoke-CheckedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][scriptblock]$Command
    )

    Write-Host "`n[VoiceGuard] $Label" -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE. Review the output above and retry."
    }
}

try {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw "Project Python environment not found at '$python'. Create/install backend\venv before running the demo."
    }
    if (-not (Test-Path -LiteralPath $vite -PathType Leaf)) {
        throw "Frontend dependencies are missing. From the frontend directory, run 'npm.cmd ci', then retry."
    }
    if (-not (Test-Path -LiteralPath $smokeTest -PathType Leaf)) {
        throw "API smoke test not found at '$smokeTest'. The repository checkout may be incomplete."
    }

    Write-Host '[VoiceGuard] Using the existing backend virtual environment and installed frontend dependencies.' -ForegroundColor DarkGray
    Write-Host '[VoiceGuard] The API smoke test uses and removes its own temporary SQLite database; demo_data is untouched.' -ForegroundColor DarkGray
    Write-Host '[VoiceGuard] Gemini is disabled. No PostgreSQL or provider credentials are required.' -ForegroundColor DarkGray

    Push-Location (Join-Path $repoRoot 'frontend')
    try {
        Invoke-CheckedCommand -Label 'Build the React/TypeScript frontend' -Command { npm.cmd run build }
    }
    finally {
        Pop-Location
    }

    Invoke-CheckedCommand -Label 'Run real API demo scenarios on isolated SQLite' -Command {
        & $python $smokeTest
    }

    $stopwatch.Stop()
    Write-Host "`n[VoiceGuard] Demo build and API verification completed successfully in $([math]::Round($stopwatch.Elapsed.TotalSeconds, 1)) seconds." -ForegroundColor Green
    Write-Host '[VoiceGuard] Scenarios: safe LOW, financial guarantee HIGH, and missing escalation CRITICAL.' -ForegroundColor Green
    exit 0
}
catch {
    $stopwatch.Stop()
    Write-Error "[VoiceGuard] Demo failed after $([math]::Round($stopwatch.Elapsed.TotalSeconds, 1)) seconds: $($_.Exception.Message)"
    exit 1
}
