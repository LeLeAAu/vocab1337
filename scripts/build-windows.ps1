param(
    [string]$Python = "python",
    [string]$InnoSetup = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
)

$ErrorActionPreference = "Stop"
$DesktopVersion = "0.85.3"
$DesktopDigest = "4c0a3f74f7b277e685aad1c584440cfcab4e0fba4068b6537be511c533feff4e"

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $Version = & $Python -c "from app_version import APP_VERSION; print(APP_VERSION)"
    if ($LASTEXITCODE -ne 0 -or $Version -notmatch '^\d+\.\d+\.\d+$') {
        throw "Could not read Vocab1337 version."
    }
    if ($env:GITHUB_REF_TYPE -eq "tag" -and $env:GITHUB_REF_NAME -ne "v$Version") {
        throw "Release tag $env:GITHUB_REF_NAME must match app_version.py (v$Version)."
    }

    New-Item -Force -ItemType Directory "build" | Out-Null
    Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/flet-dev/flet/releases/download/v$DesktopVersion/flet-windows.zip" -OutFile "build/flet-windows.zip"
    if ((Get-FileHash "build/flet-windows.zip" -Algorithm SHA256).Hash -ne $DesktopDigest) {
        throw "Flet desktop archive SHA-256 did not match."
    }
    Expand-Archive -Force -Path "build/flet-windows.zip" -DestinationPath "build/flet-desktop"
    if (!(Test-Path "build/flet-desktop/flet/flet.exe")) {
        throw "Flet desktop archive does not contain the expected client."
    }

    & $Python -m PyInstaller --noconfirm --clean --onedir --console --hide-console hide-early --name Vocab1337 `
        --collect-data flet --collect-all flet_desktop --copy-metadata flet `
        --collect-data faster_whisper `
        --add-data "build/flet-desktop/flet:flet-client" `
        --add-data "prompts:prompts" --add-data "lessons:lessons" `
        --add-data "settings.example.json:." main.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

    & $InnoSetup "/DAppVersion=$Version" "installer/vocab1337.iss"
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed." }
} finally {
    Pop-Location
}
