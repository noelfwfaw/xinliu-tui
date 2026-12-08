# Create desktop and Start Menu shortcuts for the XinLiu TUI launcher.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\install-shortcut.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\install-shortcut.ps1 -SulubaoRoot "D:\path\to\速录宝平台..."
#
# -SulubaoRoot creates an external-IME shortcut (速录宝 does the typing; the
# TUI reads its dictionary for 打词 and uses a keyboard hook for 并击 data).
#
# The shortcut runs xinliu.cmd in this repository, so the project does not
# need to be globally installed. If .venv\Scripts\python.exe exists, the
# launcher uses it automatically. With -SulubaoRoot, a second shortcut opens
# directly in the built-in chord/code-table mode.

param(
    [string]$SulubaoRoot = ""
)

$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$launcher = Join-Path $root "xinliu.cmd"
if (-not (Test-Path -LiteralPath $launcher)) {
    throw "Launcher not found: $launcher"
}

$python = (Get-Command python -ErrorAction SilentlyContinue)
$icon = if ($python -and $python.Source) { "$($python.Source),0" } else { "$env:ComSpec,0" }

# Prefer Windows Terminal when available: it handles the line-diff ANSI
# renderer and alternate screen more smoothly than legacy conhost.
$wt = (Get-Command wt.exe -ErrorAction SilentlyContinue)
$useWt = ($null -ne $wt -and $wt.Source)

# Keep the script ASCII-only so Windows PowerShell 5.x reads it reliably.
# "心流跟打器" = U+5FC3 U+6D41 U+8DDF U+6253 U+5668
$appName = -join ([char[]](0x5FC3, 0x6D41, 0x8DDF, 0x6253, 0x5668))
$linkName = "$appName.lnk"

$shell = New-Object -ComObject WScript.Shell

function New-XinLiuShortcut {
    param(
        [Parameter(Mandatory = $true)][string]$Directory,
        [Parameter(Mandatory = $true)][string]$Name
    )
    if (-not (Test-Path -LiteralPath $Directory)) {
        New-Item -ItemType Directory -Path $Directory -Force | Out-Null
    }
    $path = Join-Path $Directory $Name
    $shortcut = $shell.CreateShortcut($path)
    if ($useWt) {
        $shortcut.TargetPath = $wt.Source
        $shortcut.Arguments = "-d `"$root`" cmd.exe /c `"`"$launcher`"`""
    }
    else {
        $shortcut.TargetPath = $env:ComSpec
        $shortcut.Arguments = "/c `"`"$launcher`"`""
    }
    $shortcut.WorkingDirectory = $root
    $shortcut.WindowStyle = 1
    $shortcut.Description = "XinLiu TUI - follow-typing trainer"
    $shortcut.IconLocation = $icon
    $shortcut.Save()
    Write-Host "Created: $path"
}

$desktop = [Environment]::GetFolderPath("Desktop")
$programs = [Environment]::GetFolderPath("Programs")

New-XinLiuShortcut -Directory $desktop -Name $linkName
New-XinLiuShortcut -Directory $programs -Name $linkName

if ($SulubaoRoot) {
    if (-not (Test-Path -LiteralPath $SulubaoRoot)) {
        throw "Sulubao root not found: $SulubaoRoot"
    }
    # "速录宝" = U+901F U+5F55 U+5B9D
    $suluName = -join ([char[]](0x901F, 0x5F55, 0x5B9D))
    $chordLinkName = "$appName - $suluName.lnk"

    function New-XinLiuChordShortcut {
        param(
            [Parameter(Mandatory = $true)][string]$Directory,
            [Parameter(Mandatory = $true)][string]$Name
        )
        $path = Join-Path $Directory $Name
        $shortcut = $shell.CreateShortcut($path)
        # Target the batch launcher directly; Windows passes the quoted args.
        $shortcut.TargetPath = $launcher
        # External IME mode: 速录宝 owns the text input, the TUI records
        # physical keys through the low-level hook and words through its dict.
        $shortcut.Arguments = "--debug --sulubao `"$SulubaoRoot`""
        $shortcut.WorkingDirectory = $root
        $shortcut.WindowStyle = 1
        $shortcut.Description = "XinLiu TUI - external Sulubao input"
        $shortcut.IconLocation = $icon
        $shortcut.Save()
        Write-Host "Created: $path"
    }

    New-XinLiuChordShortcut -Directory $desktop -Name $chordLinkName
    New-XinLiuChordShortcut -Directory $programs -Name $chordLinkName
}

Write-Host ""
Write-Host "Done. Double-click a shortcut on the desktop, or search for it in the Start Menu."
