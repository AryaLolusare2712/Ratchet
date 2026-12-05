# Fresh-install check for Windows PowerShell 5.1+ (needs git and uv).
# Clones the committed repository into a temporary directory, builds a wheel,
# installs it into a brand-new virtual environment and runs the CLI offline.
#
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\fresh_install.ps1
$ErrorActionPreference = "Stop"

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $Exe $($Arguments -join ' ')" }
}

$repo = Resolve-Path (Join-Path $PSScriptRoot "..")
$work = Join-Path ([System.IO.Path]::GetTempPath()) ("ratchet-fresh-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    Write-Host "==> cloning committed HEAD into $work\src"
    Invoke-Checked git @("clone", "--quiet", "$repo", "$work\src")
    Set-Location "$work\src"

    Write-Host "==> building wheel"
    Invoke-Checked uv @("build", "--wheel", "--out-dir", "$work\dist")

    Write-Host "==> installing into a fresh virtual environment"
    Invoke-Checked uv @("venv", "--quiet", "$work\venv")
    $py = "$work\venv\Scripts\python.exe"
    $wheel = (Get-ChildItem "$work\dist\*.whl" | Select-Object -First 1).FullName
    Invoke-Checked uv @("pip", "install", "--quiet", "--python", $py, $wheel)

    Write-Host "==> running the CLI offline from an empty directory"
    New-Item -ItemType Directory -Path "$work\run" | Out-Null
    Set-Location "$work\run"
    $ratchet = "$work\venv\Scripts\ratchet.exe"
    Invoke-Checked $ratchet @("--version")
    Invoke-Checked $ratchet @("doctor")
    Invoke-Checked $ratchet @("init", "-d", "itdesk")
    Invoke-Checked $ratchet @("eval", "-d", "itdesk", "--repeats", "1", "--split", "held_out")
    Invoke-Checked $ratchet @("run", "-d", "itdesk", "--task", "it-001-reset_ok")
    Invoke-Checked $py @("-c", "import ratchet; print('import ok', ratchet.__version__)")
    Write-Host "==> fresh install OK"
}
finally {
    Set-Location $repo
    Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
}
