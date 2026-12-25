# Sets up the Squatify app on this PC. Run it again at any time.
#
#   powershell -ExecutionPolicy Bypass -File pc\setup.ps1             install
#   powershell -ExecutionPolicy Bypass -File pc\setup.ps1 -Startup    install, and start with Windows
#   powershell -ExecutionPolicy Bypass -File pc\setup.ps1 -NoStartup  no longer start with Windows

param([switch]$Startup, [switch]$NoStartup)

$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$python = Join-Path $here ".venv\Scripts\python.exe"
$pythonw = Join-Path $here ".venv\Scripts\pythonw.exe"
$link = Join-Path ([Environment]::GetFolderPath("Startup")) "Squatify.lnk"

if ($NoStartup) {
    if (Test-Path $link) { Remove-Item $link }
    Write-Host "Squatify no longer starts with Windows."
    exit 0
}

if (-not (Test-Path $python)) {
    Write-Host "Creating the Python environment..."
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv (Join-Path $here ".venv") }
    else { python -m venv (Join-Path $here ".venv") }
    if ($LASTEXITCODE -ne 0) { throw "Python 3.11 or newer is needed: https://www.python.org/downloads/" }
}

Write-Host "Installing the libraries..."
& $python -m pip install --quiet --disable-pip-version-check -r (Join-Path $here "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Installing the libraries did not work, see above." }

$config = Join-Path $here "config.json"
if (-not (Test-Path $config)) {
    Copy-Item (Join-Path $here "config.example.json") $config
    Write-Host "Created config.json. Put your Spotify client ID in it before starting."
}

if ($Startup) {
    # pythonw is Python without a console window.
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($link)
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = "-m squatify"
    $shortcut.WorkingDirectory = $here
    $shortcut.Description = "Screen and controls of the Squatify speaker"
    $shortcut.Save()
    Write-Host "Squatify starts with Windows from now on."
}

Write-Host "Done."
