# Builds CHDMAN for Windows with PyInstaller (Python and Qt bundled):
#
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1
#     -> CHDMAN-<version>-windows-<arch>.zip        (portable: unzip and run)
#     -> CHDMAN-<version>-windows-<arch>-setup.exe  (installer, if Inno Setup 6
#                                                   is installed)
#
# <arch> is x64 or arm64, matching the machine it's built on. Pass
# -NoInstaller to skip the installer. Set PYTHON to pick the interpreter
# (3.10 or later; default: python).
param([switch]$NoInstaller)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Python  = if ($env:PYTHON) { $env:PYTHON } else { "python" }
$Build   = Join-Path $PSScriptRoot "build"
$Venv    = Join-Path $Build "venv-windows"
$VenvPy  = Join-Path $Venv "Scripts\python.exe"
$Version = (Select-String -Path chdman_core.py -Pattern '^VERSION = "(.+)"').Matches[0].Groups[1].Value
$Arch    = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x64" }
$Name    = "CHDMAN-$Version-windows-$Arch"

function Invoke-Checked {
    # Run a program and stop if it fails ($ErrorActionPreference doesn't
    # cover native commands).
    & $args[0] $args[1..($args.Count - 1)]
    if ($LASTEXITCODE -ne 0) { throw "$($args[0]) failed with exit code $LASTEXITCODE" }
}

Write-Host "-> Building CHDMAN $Version ($Arch)"

if (-not (Test-Path $VenvPy)) {
    Write-Host "-> Creating build environment..."
    Invoke-Checked $Python -m venv $Venv
}
Write-Host "-> Installing build dependencies..."
Invoke-Checked $VenvPy -m pip install -q --upgrade pip
Invoke-Checked $VenvPy -m pip install -q -r requirements-build.txt

Write-Host "-> Building icon..."
Invoke-Checked $VenvPy tools\make_ico.py build\AppIcon.ico

Write-Host "-> Running PyInstaller..."
Remove-Item -Recurse -Force dist -ErrorAction SilentlyContinue
Invoke-Checked $VenvPy -m PyInstaller --noconfirm --clean --log-level WARN `
    --workpath "$Build\pyinstaller" --distpath dist CHDMAN.spec
$AppDir = Join-Path $PSScriptRoot "dist\CHDMAN"

Write-Host "-> Creating zip..."
$Zip = Join-Path $PSScriptRoot "$Name.zip"
Remove-Item -Force $Zip -ErrorAction SilentlyContinue
Compress-Archive -Path $AppDir -DestinationPath $Zip
Write-Host "Built: $Zip"

if (-not $NoInstaller) {
    $Iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
    if (-not $Iscc) {
        $Iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
                  "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
                  "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
                Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if ($Iscc) {
        Write-Host "-> Creating installer..."
        Invoke-Checked $Iscc /Q "/DAppVersion=$Version" "/DArch=$Arch" `
            "/DSourceDir=$AppDir" "/DOutputDir=$PSScriptRoot" `
            "/DIconFile=$Build\AppIcon.ico" packaging\windows\chdman.iss
        Write-Host "Built: $PSScriptRoot\$Name-setup.exe"
    } else {
        Write-Warning "Inno Setup 6 not found, so no installer was built. Install it from https://jrsoftware.org/isdl.php (or: winget install JRSoftware.InnoSetup), or pass -NoInstaller."
    }
}

Remove-Item -Recurse -Force dist
