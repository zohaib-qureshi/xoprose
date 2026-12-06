<#
.SYNOPSIS
    Creates 1-click Windows Desktop and Start Menu shortcuts for XoProse.

.DESCRIPTION
    Installs "XoProse.lnk" on the user's Desktop and in the Start Menu Programs folder,
    pointing to start_xoprose.vbs via wscript.exe with the custom scripts\xoprose.ico icon
    for silent, zero-console startup.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\install_desktop_shortcut.ps1
    powershell -ExecutionPolicy Bypass -File scripts\install_desktop_shortcut.ps1 -Uninstall
#>
[CmdletBinding()]
param(
    [switch]$DesktopOnly,
    [switch]$StartMenuOnly,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$vbsPath = Join-Path $repoRoot "start_xoprose.vbs"
$iconPath = Join-Path $PSScriptRoot "xoprose.ico"
$shortcutName = "XoProse.lnk"
$legacyShortcutName = "XoFlow.lnk"

$desktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) $shortcutName
$startMenuShortcut = Join-Path ([Environment]::GetFolderPath("Programs")) $shortcutName

$targets = @()
if (-not $StartMenuOnly) {
    $targets += [PSCustomObject]@{ Label = "Desktop"; Path = $desktopShortcut }
}
if (-not $DesktopOnly) {
    $targets += [PSCustomObject]@{ Label = "Start Menu"; Path = $startMenuShortcut }
}

if ($Uninstall) {
    foreach ($t in $targets) {
        if (Test-Path $t.Path) {
            Remove-Item -LiteralPath $t.Path -Force
            Write-Host "Removed $($t.Label) shortcut: $($t.Path)"
        } else {
            Write-Host "$($t.Label) shortcut not found: $($t.Path)"
        }
    }
    exit 0
}

if (-not (Test-Path -LiteralPath $vbsPath)) {
    throw "Launcher script not found: $vbsPath"
}

if (-not (Test-Path -LiteralPath $iconPath)) {
    $venvPython = Join-Path $repoRoot "backend\.venv\Scripts\python.exe"
    $iconGenScript = Join-Path $PSScriptRoot "generate_pwa_icons.py"
    if ((Test-Path -LiteralPath $venvPython) -and (Test-Path -LiteralPath $iconGenScript)) {
        Write-Host "Generating missing xoprose.ico..."
        & $venvPython $iconGenScript | Out-Null
    }
}

$wscriptExe = Join-Path $env:WINDIR "System32\wscript.exe"
$wshShell = New-Object -ComObject WScript.Shell

foreach ($t in $targets) {
    $parentDir = Split-Path -Parent $t.Path
    if (-not (Test-Path -LiteralPath $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }

    $shortcut = $wshShell.CreateShortcut($t.Path)
    $shortcut.TargetPath = $wscriptExe
    $shortcut.Arguments = "`"$vbsPath`""
    $shortcut.WorkingDirectory = $repoRoot
    $shortcut.Description = "XoProse - Local Voice Agent & Floating Pill HUD"
    $shortcut.WindowStyle = 1
    if (Test-Path -LiteralPath $iconPath) {
        $shortcut.IconLocation = "$iconPath,0"
    }
    $shortcut.Save()

    $legacyPath = Join-Path $parentDir $legacyShortcutName
    if (Test-Path -LiteralPath $legacyPath) {
        Remove-Item -LiteralPath $legacyPath -Force -ErrorAction SilentlyContinue
    }

    Write-Host "Created $($t.Label) shortcut: $($t.Path)"
}

Write-Host ""
Write-Host "XoProse shortcuts installed. Double-click XoProse on your Desktop or search 'XoProse' in Start Menu."
