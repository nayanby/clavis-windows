$ErrorActionPreference = 'Stop'
$workspaceRoot = $PSScriptRoot
# The installed copy lives beside the user's own OneDrive, so this is written out
# rather than hard-coded to whoever first built the app.
$deployRoot = Join-Path $env:USERPROFILE 'OneDrive\Cortex Windows'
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
