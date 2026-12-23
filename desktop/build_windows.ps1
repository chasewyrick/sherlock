#requires -version 5.1
<#
.SYNOPSIS
  Build the Sherlock Desktop app for Windows.
.DESCRIPTION
  By default creates a repo-local .venv, installs desktop/requirements.txt + PyInstaller,
  generates the icons, runs PyInstaller with desktop/sherlock.spec and zips the result:

      desktop\dist\Sherlock\Sherlock.exe            (the app - double-click to run)
      desktop\dist\Sherlock-Windows-x64.zip         (distributable; unzip anywhere and run Sherlock.exe)

.PARAMETER SkipInstall
  Skip pip install (dependencies already installed).
.PARAMETER NoVenv
  Use the current Python interpreter instead of creating/using <repo>/.venv
  (handy locally when PySide6 + PyInstaller are already installed).
.PARAMETER NoZip
  Skip creating Sherlock-Windows-x64.zip.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1 -NoVenv -SkipInstall
#>
param([switch]$SkipInstall, [switch]$NoVenv, [switch]$NoZip)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
Write-Host "[sherlock] repo: $Root"

$Venv = Join-Path $Root '.venv'
if ($NoVenv) {
  $Py = (Get-Command python -ErrorAction Stop).Source
  Write-Host "[sherlock] using current python: $Py"
} else {
  $Py = Join-Path $Venv 'Scripts\python.exe'
  if (-not (Test-Path $Py)) {
    Write-Host '[sherlock] creating .venv (Python 3.10+ required) ...'
    python -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw 'python -m venv failed' }
  }
  if (-not $SkipInstall) {
    Write-Host '[sherlock] installing desktop dependencies ...'
    & $Py -m pip install --upgrade pip --quiet
    & $Py -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt') pyinstaller --quiet
    if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
  }
}

& $Py (Join-Path $PSScriptRoot 'scripts\make_icons.py')
if ($LASTEXITCODE -ne 0) { throw 'icon generation failed' }

$Dist = Join-Path $PSScriptRoot 'dist'
$Work = Join-Path $PSScriptRoot 'build'
if (Test-Path $Dist) { Remove-Item -Recurse -Force $Dist }

Write-Host '[sherlock] running PyInstaller ...'
& $Py -m PyInstaller --noconfirm --clean --distpath $Dist --workpath $Work (Join-Path $PSScriptRoot 'sherlock.spec')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed' }

$Exe = Join-Path $Dist 'Sherlock\Sherlock.exe'
if (-not (Test-Path $Exe)) { throw "build finished but $Exe was not found" }

Write-Host '[sherlock] running packaged self-test ...'
$SelfTest = Start-Process -FilePath $Exe -ArgumentList '--selftest' -Wait -PassThru
if ($SelfTest.ExitCode -ne 0) { throw "packaged self-test failed (exit $($SelfTest.ExitCode); see %APPDATA%\Sherlock\desktop.log)" }

Write-Host '[sherlock] running packaged GUI smoke test (offscreen) ...'
$SmokeHome = Join-Path $env:TEMP ("sherlock-smoke-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $SmokeHome | Out-Null
try {
  $env:SHERLOCK_HOME = $SmokeHome
  $Smoke = Start-Process -FilePath $Exe -ArgumentList '--smoke' -Wait -PassThru
  if ($Smoke.ExitCode -ne 0) {
    $log = Join-Path $SmokeHome 'desktop.log'
    if (Test-Path $log) { Get-Content $log -Tail 25 | Write-Host }
    throw "packaged GUI smoke test failed (exit $($Smoke.ExitCode))"
  }
  $Shot = Join-Path $SmokeHome 'smoke.png'
  if (Test-Path $Shot) {
    Copy-Item $Shot (Join-Path $Dist 'smoke.png') -Force
    Write-Host "[sherlock] smoke screenshot: $(Join-Path $Dist 'smoke.png')"
  }
} finally {
  Remove-Item Env:\SHERLOCK_HOME -ErrorAction SilentlyContinue
  Remove-Item -Recurse -Force $SmokeHome -ErrorAction SilentlyContinue
}

if (-not $NoZip) {
  $Zip = Join-Path $Dist 'Sherlock-Windows-x64.zip'
  if (Test-Path $Zip) { Remove-Item $Zip -Force }
  Write-Host '[sherlock] zipping ...'
  Compress-Archive -Path (Join-Path $Dist 'Sherlock') -DestinationPath $Zip -CompressionLevel Optimal
  Write-Host "[sherlock] zip: $Zip"
}

$Size = [math]::Round((Get-ChildItem (Join-Path $Dist 'Sherlock') -Recurse -File | Measure-Object Length -Sum).Sum / 1MB, 1)
Write-Host "[sherlock] built $Exe ($Size MB)"
exit 0
