$ErrorActionPreference = "Stop"

function Wait-For([scriptblock]$Condition, [string]$Description) {
    $Deadline = (Get-Date).AddSeconds(45)
    do {
        if (& $Condition) { return }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $Deadline)
    throw "Timed out waiting for $Description."
}

$Setup = (Resolve-Path "dist/Vocab1337-Setup.exe").Path
$Root = Join-Path $env:RUNNER_TEMP "Vocab1337 smoke"
$InstallDir = Join-Path $Root "Program"
$env:LOCALAPPDATA = Join-Path $Root "User data"
$Database = Join-Path $env:LOCALAPPDATA "Vocab1337/brain_archive.db"
$Settings = Join-Path $env:LOCALAPPDATA "Vocab1337/settings.json"
$InitialLog = Join-Path $Root "install.log"
$UpdateLog = Join-Path $Root "update.log"
$Stdout = Join-Path $Root "startup.stdout.log"
$Stderr = Join-Path $Root "startup.stderr.log"
$env:VOCAB1337_SMOKE_DB = $Database
New-Item -Force -ItemType Directory $env:LOCALAPPDATA | Out-Null

try {
    $InitialArgs = '/VERYSILENT /NORESTART /DIR="{0}" /LOG="{1}"' -f $InstallDir, $InitialLog
    $Initial = Start-Process $Setup -ArgumentList $InitialArgs -Wait -PassThru
    if ($Initial.ExitCode -ne 0) { throw "First install failed: $($Initial.ExitCode)." }

    $Program = Join-Path $InstallDir "Vocab1337.exe"
    $App = Start-Process $Program -WorkingDirectory $InstallDir -RedirectStandardOutput $Stdout -RedirectStandardError $Stderr -PassThru
    Wait-For {
        if ($App.HasExited) { throw "Installed app exited during startup with code $($App.ExitCode)." }
        Test-Path $Database
    } "the first desktop launch and database initialization"
    $Mutex = [Threading.Mutex]::OpenExisting("Vocab1337.InstalledApp")
    $Mutex.Dispose()

    $Saved = '{"flashcard_review_mode":"fsrs"}'
    Set-Content -Path $Settings -Value $Saved -Encoding utf8
    @'
import os
import sqlite3
with sqlite3.connect(os.environ["VOCAB1337_SMOKE_DB"]) as db:
    db.execute("CREATE TABLE ReleaseSmoke(value TEXT)")
    db.execute("INSERT INTO ReleaseSmoke VALUES ('saved learning data')")
'@ | python -
    if ($LASTEXITCODE -ne 0) { throw "Could not prepare test data." }

    $UpdateArgs = '/VERYSILENT /NORESTART /VOCAB1337UPDATE /DIR="{0}" /LOG="{1}"' -f $InstallDir, $UpdateLog
    $Update = Start-Process $Setup -ArgumentList $UpdateArgs -PassThru
    $Client = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($App.Id) AND Name='flet.exe'"
    if (!$Client) { throw "Bundled Flet client was not started." }
    $Window = Get-Process -Id $Client.ProcessId
    if (!$Window.CloseMainWindow()) { throw "The installed desktop window could not close." }
    if (!$Update.WaitForExit(90000)) { throw "Update installer timed out." }
    if ($Update.ExitCode -ne 0) { throw "Update installer failed: $($Update.ExitCode)." }
    Wait-For {
        Get-Process -Name "Vocab1337" -ErrorAction SilentlyContinue |
            Where-Object { $_.Id -ne $App.Id -and $_.Path -eq $Program }
    } "Vocab1337 to reopen after installation"
    if ((Get-Content $Settings -Raw).Trim() -ne $Saved) { throw "Settings were changed by the update." }
    @'
import os
import sqlite3
with sqlite3.connect(os.environ["VOCAB1337_SMOKE_DB"]) as db:
    assert db.execute("SELECT value FROM ReleaseSmoke").fetchone() == ("saved learning data",)
'@ | python -
    if ($LASTEXITCODE -ne 0) { throw "Saved learning data was lost." }
} catch {
    foreach ($Log in @($InitialLog, $UpdateLog, $Stdout, $Stderr, (Join-Path $env:LOCALAPPDATA "Vocab1337/logs/app.log"))) {
        if (Test-Path $Log) {
            Write-Host $Log
            Get-Content $Log -Tail 40
        }
    }
    throw
}
