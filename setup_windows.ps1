<#
.SYNOPSIS
    One-click Windows setup script for XoProse.

.DESCRIPTION
    Verifies Python 3.12+ and Node.js 18+, creates backend\.venv, installs Python
    dependencies, builds the production React frontend + PWA assets, generates PWA
    icons, and installs Desktop & Start Menu shortcuts.

.PARAMETER AutoInstallPrereqs
    Automatically install missing Python 3.12 / Node.js LTS via winget without prompting.

.PARAMETER SkipShortcuts
    Skip creating Desktop and Start Menu shortcuts.

.PARAMETER Launch
    Launch XoProse (start_xoprose.vbs) automatically after setup finishes.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
#>
[CmdletBinding()]
param(
    [switch]$AutoInstallPrereqs,
    [switch]$SkipShortcuts,
    [switch]$Launch
)

$ErrorActionPreference = 'Stop'
$RepoRoot = $PSScriptRoot

function Write-Step {
    param([string]$Message)
    Write-Host "`n==> $Message" -ForegroundColor Cyan
}

function Write-Ok {
    param([string]$Message)
    Write-Host "    [OK] $Message" -ForegroundColor Green
}

function Write-Warn {
    param([string]$Message)
    Write-Host "    [!] $Message" -ForegroundColor Yellow
}

function Refresh-Path {
    $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machinePath;$userPath"
}

function Find-Python312 {
    # Prefer py launcher for Python 3.12+
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($ver in @('-3.13', '-3.12', '-3')) {
            try {
                $out = & py $ver -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and $out) {
                    $parts = $out.Trim().Split('.')
                    if ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 12) {
                        $exe = (& py $ver -c "import sys; print(sys.executable)" 2>$null).Trim()
                        return @{ Exe = $exe; Version = $out.Trim() }
                    }
                }
            } catch {
                # try next
            }
        }
    }

    if (Get-Command python -ErrorAction SilentlyContinue) {
        try {
            $out = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out) {
                $parts = $out.Trim().Split('.')
                if ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 12) {
                    $exe = (& python -c "import sys; print(sys.executable)" 2>$null).Trim()
                    return @{ Exe = $exe; Version = $out.Trim() }
                }
            }
        } catch {
            # fall through
        }
    }

    return $null
}

function Find-NodeJs {
    if ((Get-Command node -ErrorAction SilentlyContinue) -and (Get-Command npm -ErrorAction SilentlyContinue)) {
        try {
            $ver = (& node --version 2>$null).Trim().TrimStart('v')
            $major = [int]($ver.Split('.')[0])
            if ($major -ge 18) {
                return $ver
            }
        } catch {
            # fall through
        }
    }
    return $null
}

function Install-WithWinget {
    param(
        [string]$PackageId,
        [string]$FriendlyName
    )
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "$FriendlyName is required, and winget is not available. Please install $FriendlyName manually and re-run this script."
    }

    if (-not $AutoInstallPrereqs) {
        $reply = Read-Host "$FriendlyName was not found. Install it now via winget? [Y/n]"
        if ($reply -and $reply.Trim().ToLower() -notin @('y', 'yes')) {
            throw "$FriendlyName is required to set up XoProse."
        }
    }

    Write-Host "    Installing $FriendlyName via winget..." -ForegroundColor Gray
    & winget install --id $PackageId -e --source winget --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) {
        throw "winget failed to install $FriendlyName (exit code $LASTEXITCODE)."
    }
    Refresh-Path
}

Write-Host "==========================================" -ForegroundColor DarkCyan
Write-Host "  XoProse - One-Click Windows Setup" -ForegroundColor White
Write-Host "==========================================" -ForegroundColor DarkCyan

# 1. Check Python 3.12+
Write-Step "Checking Python 3.12+"
$pythonInfo = Find-Python312
if (-not $pythonInfo) {
    Install-WithWinget -PackageId 'Python.Python.3.12' -FriendlyName 'Python 3.12'
    $pythonInfo = Find-Python312
    if (-not $pythonInfo) {
        throw "Python 3.12+ was installed but is not on PATH yet. Please open a new PowerShell window and re-run setup_windows.ps1."
    }
}
Write-Ok "Found Python $($pythonInfo.Version) ($($pythonInfo.Exe))"

# 2. Check Node.js 18+
Write-Step "Checking Node.js 18+"
$nodeVer = Find-NodeJs
if (-not $nodeVer) {
    Install-WithWinget -PackageId 'OpenJS.NodeJS.LTS' -FriendlyName 'Node.js LTS'
    $nodeVer = Find-NodeJs
    if (-not $nodeVer) {
        throw "Node.js 18+ was installed but is not on PATH yet. Please open a new PowerShell window and re-run setup_windows.ps1."
    }
}
Write-Ok "Found Node.js v$nodeVer"

# 3. Backend virtual environment & Python packages
Write-Step "Setting up Python backend environment (backend\.venv)"
$BackendDir = Join-Path $RepoRoot 'backend'
$VenvDir = Join-Path $BackendDir '.venv'
$VenvPython = Join-Path $VenvDir 'Scripts\python.exe'
$DataDir = Join-Path $BackendDir 'data'

if (-not (Test-Path $DataDir)) {
    New-Item -ItemType Directory -Path $DataDir -Force | Out-Null
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "    Creating virtual environment..." -ForegroundColor Gray
    & $pythonInfo.Exe -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create Python virtual environment."
    }
}
Write-Ok "Virtual environment ready"

Write-Host "    Installing Python dependencies (this may take a few minutes on first run)..." -ForegroundColor Gray
& $VenvPython -m pip install --upgrade pip --quiet
& $VenvPython -m pip install -r (Join-Path $BackendDir 'requirements.txt')
if ($LASTEXITCODE -ne 0) {
    throw "pip install failed (exit code $LASTEXITCODE)."
}
Write-Ok "Python dependencies installed"

# 4. Frontend dependencies & production build
Write-Step "Building production frontend (frontend\dist)"
$FrontendDir = Join-Path $RepoRoot 'frontend'
Push-Location $FrontendDir
try {
    if (Test-Path (Join-Path $FrontendDir 'package-lock.json')) {
        & npm ci
    } else {
        & npm install
    }
    if ($LASTEXITCODE -ne 0) {
        throw "npm install failed (exit code $LASTEXITCODE)."
    }

    & npm run build
    if ($LASTEXITCODE -ne 0) {
        throw "Frontend build failed (exit code $LASTEXITCODE)."
    }
} finally {
    Pop-Location
}
Write-Ok "Frontend built at frontend\dist"

# 5. Generate PWA icons
$IconScript = Join-Path $RepoRoot 'scripts\generate_pwa_icons.py'
if (Test-Path $IconScript) {
    Write-Step "Generating PWA icons"
    & $VenvPython $IconScript
    if ($LASTEXITCODE -ne 0) {
        Write-Warn "PWA icon generation exited with code $LASTEXITCODE (non-fatal)."
    } else {
        Write-Ok "PWA icons generated"
    }
}

# 6. Install Desktop & Start Menu shortcuts
$ShortcutScript = Join-Path $RepoRoot 'scripts\install_desktop_shortcut.ps1'
if (-not $SkipShortcuts -and (Test-Path $ShortcutScript)) {
    Write-Step "Installing Desktop and Start Menu shortcuts"
    & powershell -ExecutionPolicy Bypass -File $ShortcutScript
    if ($LASTEXITCODE -ne 0) {
        Write-Warn "Shortcut installation exited with code $LASTEXITCODE (non-fatal)."
    } else {
        Write-Ok "Shortcuts installed"
    }
}

Write-Host "`n==========================================" -ForegroundColor DarkGreen
Write-Host "  XoProse setup complete!" -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor DarkGreen
Write-Host "  Launch anytime via:" -ForegroundColor White
Write-Host "    - Your 'XoProse' Desktop / Start Menu shortcut" -ForegroundColor Gray
Write-Host "    - Double-clicking start_xoprose.vbs" -ForegroundColor Gray
Write-Host "    - Dashboard: http://127.0.0.1:8765" -ForegroundColor Gray
Write-Host "    - Hotkey:    Ctrl + Win (Dictate)`n" -ForegroundColor Gray

if ($Launch) {
    Start-Process -FilePath 'wscript.exe' -ArgumentList "`"$(Join-Path $RepoRoot 'start_xoprose.vbs')`""
    Write-Ok "XoProse launched in background"
}
