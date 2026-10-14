$ErrorActionPreference = 'Stop'
$workspaceRoot = $PSScriptRoot
$deployRoot = 'C:\Users\nayan\OneDrive\Cortex Windows'
$packageRoot = Join-Path $workspaceRoot 'dist\Clinical Notes Library'
Push-Location $workspaceRoot
try {
    python -m PyInstaller ClinicalNotesDesktop.spec --noconfirm --distpath dist --workpath build
    if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
    New-Item -ItemType Directory -Force -Path $deployRoot | Out-Null
    # Copy only the executable and runtime. Never copy, mirror, or remove data.
    Copy-Item -LiteralPath (Join-Path $packageRoot 'Clinical Notes Library.exe') -Destination $deployRoot -Force
    $runtimeRoot = Join-Path $deployRoot '_internal'
    New-Item -ItemType Directory -Force -Path $runtimeRoot | Out-Null
    Get-ChildItem -LiteralPath (Join-Path $packageRoot '_internal') | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $runtimeRoot -Recurse -Force
    }
    Write-Host "Built and deployed to $deployRoot. Existing data preserved."
} finally {
    Pop-Location
}
