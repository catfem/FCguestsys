<#
.SYNOPSIS
    FCguestsys installer for Windows - the Team 8806 workshop sign-in kiosk. Safe to run again.

.DESCRIPTION
    Checks for Python 3.12+ (offers to install it with winget), downloads the project if this
    file is not inside it, creates .venv, installs the packages and face models, writes .env
    with a secret key and admin password, and starts the real server once to prove it works.
    Run again (to update), it first saves a backup of the data already there.
    Optional: restoring a backup, a self-signed HTTPS certificate, demo data, and a scheduled
    task that starts the server when Windows boots.

    The same steps as install.sh on Linux and macOS; the settings, the self-check and the
    summary run from scripts/install_helper.py in both.

.EXAMPLE
    install.cmd -Https

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install.ps1 -Https -Demo -ClosingTime 21:30

.EXAMPLE
    install.cmd -Restore C:\Users\mentor\Downloads\fcguestsys-backup-2026-12-04-2130.zip

.EXAMPLE
    & ([scriptblock]::Create((irm https://raw.githubusercontent.com/catfem/FCguestsys/main/install.ps1))) -Dir C:\fcguestsys -Https

.NOTES
    Signed with the team's code-signing certificate, install-signing.cer. Any change to this file
    breaks the signature: sign it again afterwards (see CONTRIBUTING.md). Keep it ASCII.
#>
[CmdletBinding()]
param(
    # Where to install
    [string]$Dir = '',
    [string]$Repo = 'https://github.com/catfem/FCguestsys',
    [string]$Branch = 'main',
    [string]$Python = '',
    # Settings written to .env (existing values are kept unless you pass the option)
    [string]$Location = '',
    [string]$LocationZh = '',
    [string]$ClosingTime = '',
    [string]$Language = '',
    [string]$AdminUser = '',
    [string]$AdminPassword = '',
    [string]$PublicUrl = '',
    [string]$ListenAddress = '0.0.0.0',
    [int]$Port = 8000,
    # Extras
    [string]$Restore = '',
    [switch]$Https,
    [switch]$Demo,
    [switch]$Service,
    [switch]$Start,
    [switch]$Yes,
    [switch]$Help
)

Set-StrictMode -Version 3.0
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'  # the progress bar makes downloads very slow in PowerShell 5.1

$MinPyMinor = 12
$TaskName = 'FCguestsys'
$OnWindows = [System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT
# The classic console font has no check mark; Windows Terminal does.
if ($env:WT_SESSION -or -not $OnWindows) { $Mark = [string][char]0x2713 } else { $Mark = 'ok' }

$Usage = @'
Usage: install.cmd [options]
   or: powershell -ExecutionPolicy Bypass -File .\install.ps1 [options]

Where to install
  -Dir DIR               Download into DIR when not run from the project (default: .\FCguestsys)
  -Repo URL              GitHub repository (default: https://github.com/catfem/FCguestsys)
  -Branch NAME           Branch to download (default: main)
  -Python PATH           Python 3.12+ to use (default: the newest one found)

Settings written to .env (existing values are kept unless you pass the option)
  -Location TEXT         Name on the kiosk masthead in English
  -LocationZh TEXT       The same in Chinese
  -ClosingTime HH:MM     Closing time (default: 00:00, midnight). The workshop stays open, but
                         the mentors still in get a notification, and hours of people who never
                         sign out stop there
  -Language CODE         Interface language: auto (follow each browser), en, or zh-Hant
  -AdminUser NAME        Username of the first admin account (default: admin)
  -AdminPassword PW      Its password (default: ask, or generate one with -Yes). Only used to
                         create the first account; later, change passwords in the admin panel
  -PublicUrl URL         The https:// address of your Cloudflare Tunnel (see README). Also makes
                         kiosks need pairing (FC_KIOSK_ACCESS=paired). "off" clears it
  -ListenAddress ADDR    Address the server listens on (default: 0.0.0.0, all networks)
  -Port N                Port (default: 8000)

Extras
  -Https                 Create a self-signed certificate, so tablets and other PCs on the
                         network can use their camera (browsers require HTTPS for that)
  -Demo                  Add a demo team and three weeks of workshop visits (empty database only)
  -Restore FILE          Restore a backup (System > Backup and restore > Download backup, or
                         data\backups): everyone, their face photos, the log, points, accounts.
                         Replaces what the database holds; that is saved as a backup first
  -Service               Start the server whenever Windows boots, even before anyone signs in
                         (a scheduled task; needs PowerShell opened with "Run as administrator")
  -Start                 Start the server in this window when the install finishes
  -Yes                   Never ask questions; generate anything that is missing
  -Help                  Show this help
'@

# --------------------------------------------------------------------- output
# Shared, changing state lives in one hashtable: it behaves the same whether this runs as a
# file or as a script block downloaded with irm.
$State = @{ Step = 0; StoppedTask = $false }
function Write-Step([string]$Text) {
    $State.Step = $State.Step + 1
    Write-Host ''
    Write-Host ('{0:D2}  {1}' -f $State.Step, $Text) -ForegroundColor White
}
function Get-NextStep { $State.Step = $State.Step + 1; return $State.Step }
function Write-Info([string]$Text) { Write-Host "    $Text" }
function Write-Ok([string]$Text) {
    Write-Host '    ' -NoNewline
    Write-Host $Mark -ForegroundColor Green -NoNewline
    Write-Host " $Text"
}
function Write-Warn([string]$Text) {
    Write-Host '    ' -NoNewline
    Write-Host '!' -ForegroundColor Yellow -NoNewline
    Write-Host " $Text"
}
# Errors already explained by the helper are thrown with this text and not printed twice.
$Reported = 'FCGUESTSYS_ALREADY_REPORTED'

# Run a program and stop the install if it fails. stderr is left alone: in Windows
# PowerShell 5.1 redirecting it turns every pip warning into an error.
function Invoke-Checked([string]$Exe, [string[]]$Arguments, [string]$Failure) {
    $ErrorActionPreference = 'Continue'
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw $Failure }
}
function Invoke-Helper([string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    & $VPy 'scripts/install_helper.py' @Arguments
    if ($LASTEXITCODE -ne 0) { throw $Reported }
}
# Run a program, show its output, and return whether it succeeded; never stops the install.
# (Out-Host keeps the program's output out of the return value.)
function Invoke-Quietly([string]$Exe, [string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    & $Exe @Arguments | Out-Host
    return ($LASTEXITCODE -eq 0)
}

function Read-YesNo([string]$Question, [bool]$Default) {
    if (-not $Interactive) { return $Default }
    if ($Default) { $hint = 'Y/n' } else { $hint = 'y/N' }
    $answer = Read-Host "    $Question [$hint]"
    if (-not $answer) { return $Default }
    return $answer.Trim().ToLower().StartsWith('y')
}

# Returns @{ Path; Version } for a Python 3.12+ interpreter, or $null.
function Find-PythonAt([string]$Exe, [string[]]$PreArgs) {
    if (-not (Get-Command $Exe -ErrorAction SilentlyContinue)) { return $null }
    $ErrorActionPreference = 'Continue'
    $code = 'import sys;print(sys.version_info[0]);print(sys.version_info[1]);print(sys.executable)'
    try {
        $out = @(& $Exe @PreArgs -c $code 2>$null)
    } catch {
        return $null
    }
    if ($LASTEXITCODE -ne 0 -or $out.Count -lt 3) { return $null }
    $major = 0; $minor = 0
    if (-not [int]::TryParse([string]$out[0], [ref]$major) -or -not [int]::TryParse([string]$out[1], [ref]$minor)) { return $null }
    if ($major -ne 3 -or $minor -lt $MinPyMinor) { return $null }
    return [pscustomobject]@{ Path = ([string]$out[2]).Trim(); Version = "$major.$minor" }
}

function Find-Python {
    if ($Python) { return Find-PythonAt $Python @() }
    if ($OnWindows) {
        # The py launcher knows every installed version. "python" may be the Microsoft Store
        # placeholder, which prints a hint and fails - Find-PythonAt then skips it.
        foreach ($version in @('3.14', '3.13', '3.12')) {
            $found = Find-PythonAt 'py' @("-$version")
            if ($found) { return $found }
        }
        foreach ($exe in @('python', 'python3')) {
            $found = Find-PythonAt $exe @()
            if ($found) { return $found }
        }
        return $null
    }
    foreach ($exe in @('python3.14', 'python3.13', 'python3.12', 'python3')) {
        $found = Find-PythonAt $exe @()
        if ($found) { return $found }
    }
    return $null
}

function Test-Project([string]$Path) {
    if (-not $Path) { return $false }
    $requirements = Join-Path $Path 'requirements.txt'
    $main = Join-Path (Join-Path $Path 'app') 'main.py'
    return ((Test-Path -LiteralPath $requirements) -and (Test-Path -LiteralPath $main))
}

function Test-Administrator {
    if (-not $OnWindows) { return $false }
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# Windows will not replace files a running server has open, so stop the server on this port
# (from the scheduled task or a run-server.cmd window) while the packages are updated.
function Stop-OldServer {
    if (-not $OnWindows) { return }
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($task -and [string]$task.State -eq 'Running') {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        $State.StoppedTask = $true
    }
    $pattern = '*app.main:create_app*--port ' + $Port + '*'
    $running = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -like $pattern })
    foreach ($process in $running) { Stop-Process -Id $process.ProcessId -Force -ErrorAction SilentlyContinue }
    if ($State.StoppedTask -or $running.Count) {
        Write-Info "Stopped the server on port $Port while the packages are updated"
    }
}

# ----------------------------------------------------------------------- main
if ($Help) { Write-Host $Usage; return }

$Interactive = (-not $Yes) -and [Environment]::UserInteractive -and -not [Console]::IsInputRedirected
$VPy = ''
$failed = $false
$savedEncoding = $null
$savedEnv = @{}
$installEnv = @{
    PYTHONUTF8 = '1'; PYTHONIOENCODING = 'utf-8'
    FC_INSTALL_LOCATION = $Location; FC_INSTALL_LOCATION_ZH = $LocationZh
    FC_INSTALL_CLOSING_TIME = $ClosingTime; FC_INSTALL_LANGUAGE = $Language
    FC_INSTALL_ADMIN_USER = $AdminUser; FC_INSTALL_ADMIN_PASSWORD = $AdminPassword
    FC_INSTALL_PUBLIC_URL = $PublicUrl
}
Push-Location

try {
    # ---------------------------------------------------------- checks first
    if ($Port -lt 1 -or $Port -gt 65535) { throw '-Port must be a number from 1 to 65535.' }
    if ($ClosingTime -and $ClosingTime -notmatch '^([01]?[0-9]|2[0-3]):[0-5][0-9]$') {
        throw '-ClosingTime must look like 21:00 (24-hour clock).'
    }
    if ($Language -and $Language -notmatch '^(auto|en|en-.*|zh-Hant|zh-TW|zh-HK|zh-MO|zh_TW|zh_HK)$') {
        throw '-Language must be auto, en or zh-Hant.'
    }
    if ($Service -and $Start) { throw 'Use either -Service (runs in the background) or -Start, not both.' }
    if ($Restore) {
        if ($Demo) { throw 'Use either -Restore or -Demo, not both.' }
        if (-not (Test-Path -LiteralPath $Restore -PathType Leaf)) { throw "-Restore: cannot find $Restore." }
        # Full path: the install changes to the project folder.
        $Restore = (Resolve-Path -LiteralPath $Restore).ProviderPath
    }
    if ($Service -and -not $OnWindows) { throw '-Service is for Windows. On Linux, run install.sh --service.' }
    if ($Service -and -not (Test-Administrator)) {
        throw '-Service needs an administrator PowerShell: right-click PowerShell, choose "Run as administrator", and run this again.'
    }
    if ($Language -like 'en-*') { $Language = 'en'; $installEnv.FC_INSTALL_LANGUAGE = 'en' }

    # Python and this window both speak UTF-8, so Chinese names survive the trip.
    try {
        $savedEncoding = [Console]::OutputEncoding
        [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
    } catch {
        $savedEncoding = $null
    }
    foreach ($name in $installEnv.Keys) {
        $savedEnv[$name] = [Environment]::GetEnvironmentVariable($name)
        [Environment]::SetEnvironmentVariable($name, $installEnv[$name])
    }
    # Older Windows PowerShell talks to GitHub with TLS 1.0 unless told otherwise.
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    } catch { }

    # ---------------------------------------------------------------- python
    Write-Step 'Checking Python'
    $py = Find-Python
    if (-not $py -and $Python) { throw "-Python '$Python' was not found or is older than 3.$MinPyMinor." }
    if (-not $py -and $OnWindows -and (Get-Command winget -ErrorAction SilentlyContinue)) {
        if ($Yes -or (Read-YesNo 'Python 3.12 or newer was not found. Install Python 3.13 for this user with winget?' $true)) {
            Write-Info 'Installing Python 3.13 with winget (a minute or two)'
            # The exit code is not checked: winget also "fails" when it is already installed.
            Invoke-Quietly 'winget' @('install', '--exact', '--id', 'Python.Python.3.13', '--scope', 'user', '--silent',
                '--accept-package-agreements', '--accept-source-agreements') | Out-Null
            # This window's PATH is not refreshed; look in the default per-user location.
            $installed = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
            if (Test-Path -LiteralPath $installed) { $py = Find-PythonAt $installed @() }
            if (-not $py) { $py = Find-Python }
        }
    }
    if (-not $py) {
        if ($OnWindows) {
            throw "Python 3.$MinPyMinor or newer is required. Install it from https://www.python.org/downloads/windows/ (tick 'Add python.exe to PATH'), or run: winget install Python.Python.3.13"
        }
        throw "Python 3.$MinPyMinor or newer is required."
    }
    $PyExe = $py.Path
    Write-Ok "Python $($py.Version) at $PyExe"

    # --------------------------------------------------------------- project
    Write-Step 'Locating the project'
    $scriptDir = ''
    if ($PSCommandPath) { $scriptDir = Split-Path -Parent $PSCommandPath }
    if (-not $Dir -and (Test-Project $scriptDir)) {
        $Root = $scriptDir
        Write-Ok "Using this copy: $Root"
    } else {
        if ($Dir) {
            $Root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Dir)
        } else {
            $Root = Join-Path (Get-Location).ProviderPath 'FCguestsys'
        }
        if (Test-Project $Root) {
            Write-Ok "Using the existing copy in $Root"
        } else {
            if ((Test-Path -LiteralPath $Root) -and (Get-ChildItem -LiteralPath $Root -Force | Select-Object -First 1)) {
                throw "$Root exists and is not an FCguestsys copy. Choose another -Dir."
            }
            $repoWeb = $Repo -replace '\.git$', ''
            if (Get-Command git -ErrorAction SilentlyContinue) {
                Write-Info "Cloning $repoWeb ($Branch) into $Root"
                Invoke-Checked 'git' @('clone', '--depth', '1', '--branch', $Branch, "$repoWeb.git", $Root) `
                    'git clone failed. Check the -Repo and -Branch, and your internet connection.'
            } else {
                $zipUrl = "$repoWeb/archive/refs/heads/$Branch.zip"
                Write-Info "Downloading $zipUrl (git is not installed)"
                $tmp = Join-Path ([IO.Path]::GetTempPath()) ('fcguestsys-' + [guid]::NewGuid().ToString('N'))
                New-Item -ItemType Directory -Path $tmp | Out-Null
                try {
                    $zip = Join-Path $tmp 'source.zip'
                    try {
                        Invoke-WebRequest -Uri $zipUrl -OutFile $zip -UseBasicParsing
                    } catch {
                        throw "Could not download $zipUrl. Check the -Repo and -Branch, and your internet connection."
                    }
                    Expand-Archive -LiteralPath $zip -DestinationPath $tmp
                    $top = Get-ChildItem -LiteralPath $tmp -Directory | Select-Object -First 1
                    if (-not $top) { throw "The download from $zipUrl was empty." }
                    New-Item -ItemType Directory -Force -Path $Root | Out-Null
                    Get-ChildItem -LiteralPath $top.FullName -Force | Move-Item -Destination $Root
                } finally {
                    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
                }
            }
            if (-not (Test-Project $Root)) {
                throw "Branch '$Branch' does not contain the app. Pass the branch that does with -Branch."
            }
            Write-Ok "Downloaded into $Root"
        }
    }
    Set-Location -LiteralPath $Root
    New-Item -ItemType Directory -Force -Path (Join-Path $Root 'data') | Out-Null

    # ------------------------------------------------------------ virtualenv
    Write-Step 'Installing Python packages'
    Stop-OldServer
    $Venv = Join-Path $Root '.venv'
    if ($OnWindows) { $VPy = Join-Path $Venv 'Scripts\python.exe' } else { $VPy = Join-Path (Join-Path $Venv 'bin') 'python' }
    if ((Test-Path -LiteralPath $Venv) -and -not (Test-Path -LiteralPath $VPy)) {
        Write-Warn 'The existing .venv was made on another system (WSL or Linux); recreating it.'
        Remove-Item -LiteralPath $Venv -Recurse -Force
    } elseif ((Test-Path -LiteralPath $VPy) -and -not (Find-PythonAt $VPy @())) {
        Write-Warn 'The existing .venv uses an older Python; recreating it.'
        Remove-Item -LiteralPath $Venv -Recurse -Force
    }
    if (-not (Test-Path -LiteralPath $VPy)) {
        Invoke-Checked $PyExe @('-m', 'venv', $Venv) "Could not create a virtualenv with $PyExe."
        Write-Ok 'Created .venv'
    }
    $pipFailure = 'pip could not install the packages (see the error above). If the server is running in another window, stop it and run this again.'
    Invoke-Checked $VPy @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '--upgrade', 'pip') $pipFailure
    Invoke-Checked $VPy @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '-r', 'requirements.txt') $pipFailure
    # No double quotes in code passed to Python: Windows PowerShell 5.1 drops them.
    $ErrorActionPreference = 'Continue'
    $versions = & $VPy -c "import cv2, fastapi; print('OpenCV ' + cv2.__version__ + ', FastAPI ' + fastapi.__version__)"
    $loaded = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = 'Stop'
    if (-not $loaded) {
        throw 'OpenCV is installed but will not load. Install the Microsoft Visual C++ Redistributable (https://aka.ms/vs/17/release/vc_redist.x64.exe) and run this again.'
    }
    Write-Ok ([string]$versions)

    # ---------------------------------------------------------------- models
    Write-Step 'Downloading face models'
    Invoke-Checked $VPy @('scripts/download_models.py') 'The face models could not be downloaded (see above).'

    # ---------------------------------------------------------------- backup
    # Running the installer again (to update) never loses data: what the database holds is
    # saved first, faces included. Restore it with -Restore, or on the System page.
    if (Test-Path -LiteralPath '.env') {
        Write-Step 'Backing up the existing data'
        Invoke-Checked $VPy @('-m', 'app.backup', 'save', '--label', 'before-install', '--if-data') 'The existing data could not be backed up (see above), so nothing was changed.'
    }

    # ------------------------------------------------------- shared steps
    # Settings, the self-check, the certificate and the summary are in
    # scripts/install_helper.py, shared with install.sh. Values travel in FC_INSTALL_*
    # environment variables, so quotes and spaces in them need no escaping.
    $configure = @('configure', '--step', (Get-NextStep))
    if (-not $Interactive) { $configure += '--no-input' }
    Invoke-Helper $configure
    [Environment]::SetEnvironmentVariable('FC_INSTALL_ADMIN_PASSWORD', $null)

    if ($Restore) {
        Write-Step 'Restoring the backup'
        Invoke-Checked $VPy @('-m', 'app.backup', 'restore', '--yes', $Restore) 'The backup was not restored (see above). Nothing in the database was changed.'
    }

    # After a restore, this also checks that the server starts with the restored data.
    Invoke-Helper @('self-check', '--step', (Get-NextStep))
    if ($Https) { Invoke-Helper @('cert', '--step', (Get-NextStep)) }
    if ($OnWindows) { Invoke-Helper @('launcher', '--host', $ListenAddress, '--port', $Port) }

    if ($Demo) {
        Write-Step 'Adding demo data'
        if (-not (Invoke-Quietly $VPy @('scripts/seed_demo.py'))) {
            Write-Warn 'Demo data was not added (the database already has people).'
        }
    }
    if ($State.StoppedTask -and -not $Service -and -not $Start) {
        Start-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Write-Ok "Started the '$TaskName' task again"
    }

    # --------------------------------------------------------------- service
    if ($Service) {
        Write-Step 'Starting the server with Windows'
        $launcher = Join-Path $Root 'data\run-server.cmd'
        $cmd = Join-Path $env:SystemRoot 'System32\cmd.exe'
        # /s with outer quotes keeps the inner quotes, whatever characters the path holds.
        $action = New-ScheduledTaskAction -Execute $cmd -Argument ('/d /s /c ""' + $launcher + '" --log"') -WorkingDirectory $Root
        $trigger = New-ScheduledTaskTrigger -AtStartup
        $account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        # S4U: runs as this account without anyone signed in, and without storing a password.
        $principal = New-ScheduledTaskPrincipal -UserId $account -LogonType S4U -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
            -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
            -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName $TaskName -Description 'FCguestsys - Team 8806 workshop sign-in kiosk' `
            -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
        if ($ListenAddress -ne '127.0.0.1') {
            $rule = "FCguestsys kiosk (TCP $Port)"
            if (-not (Get-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue)) {
                New-NetFirewallRule -DisplayName $rule -Direction Inbound -Action Allow -Protocol TCP `
                    -LocalPort $Port -Profile Domain, Private | Out-Null
            }
            Write-Ok "Firewall: port $Port open on private and domain networks"
        }
        Start-ScheduledTask -TaskName $TaskName
        Write-Ok "Scheduled task '$TaskName' runs as $account at every start-up; logs: data\server.log"
        if (-not (Invoke-Quietly $VPy @('scripts/install_helper.py', 'wait', '--host', $ListenAddress, '--port', $Port, '--seconds', '45'))) {
            Write-Warn "The task started but the server does not answer yet. See $Root\data\server.log"
        }
        Write-Info "Remove it with: Unregister-ScheduledTask -TaskName $TaskName -Confirm:`$false"
    }

    # --------------------------------------------------------------- summary
    $summary = @('summary', '--step', (Get-NextStep), '--host', $ListenAddress, '--port', $Port)
    if ($Service) { $summary += '--service' }
    if ($Start) { $summary += '--start' }
    if ($Restore) { $summary += '--restored' }
    Invoke-Helper $summary

    if ($Start) {
        Write-Host ''
        Write-Host '    Starting the server. Stop it with Ctrl+C.'
        Write-Host ''
        $run = @('-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', $ListenAddress, '--port', $Port, '--proxy-headers')
        if ((Test-Path -LiteralPath 'data\tls\cert.pem') -and (Test-Path -LiteralPath 'data\tls\key.pem')) {
            $run += @('--ssl-keyfile', 'data\tls\key.pem', '--ssl-certfile', 'data\tls\cert.pem')
        }
        $ErrorActionPreference = 'Continue'
        & $VPy @run
    }
} catch {
    $failed = $true
    $message = $_.Exception.Message
    if ($message -ne $Reported) {
        Write-Host ''
        Write-Host 'Install stopped: ' -ForegroundColor Red -NoNewline
        Write-Host $message
    }
} finally {
    foreach ($name in $savedEnv.Keys) { [Environment]::SetEnvironmentVariable($name, $savedEnv[$name]) }
    if ($savedEncoding) { try { [Console]::OutputEncoding = $savedEncoding } catch { } }
    Pop-Location
}

# Opened with "Run with PowerShell" or a double-click: keep the window open so the
# generated admin password (or the error) can be read.
if ($PSCommandPath -and $Interactive -and -not $Start -and
    [Environment]::CommandLine -like ('*' + [IO.Path]::GetFileName($PSCommandPath) + '*') -and
    [Environment]::CommandLine -notlike '*-NoExit*') {
    Write-Host ''
    Read-Host 'Press Enter to close' | Out-Null
}
if ($failed) {
    if ($PSCommandPath) { exit 1 }
}

# SIG # Begin signature block
# MIIHswYJKoZIhvcNAQcCoIIHpDCCB6ACAQExDzANBglghkgBZQMEAgEFADB5Bgor
# BgEEAYI3AgEEoGswaTA0BgorBgEEAYI3AgEeMCYCAwEAAAQQH8w7YFlLCE63JNLG
# KX7zUQIBAAIBAAIBAAIBAAIBADAxMA0GCWCGSAFlAwQCAQUABCAIcOs6E5395DtN
# 1eBRNrFXb4FgjqbO0BMKJx+lredln6CCBHQwggRwMIIC2KADAgECAhQlnGA97zeW
# /7e7WGqtpfzZwVHLTDANBgkqhkiG9w0BAQsFADBHMS0wKwYDVQQDDCRGQ2d1ZXN0
# c3lzIGluc3RhbGxlciAoRlJDIFRlYW0gODgwNikxFjAUBgNVBAoMDUZSQyBUZWFt
# IDg4MDYwHhcNMjYxMjAzMDcxMzAwWhcNMzYxMjAzMDcxMzAwWjBHMS0wKwYDVQQD
# DCRGQ2d1ZXN0c3lzIGluc3RhbGxlciAoRlJDIFRlYW0gODgwNikxFjAUBgNVBAoM
# DUZSQyBUZWFtIDg4MDYwggGiMA0GCSqGSIb3DQEBAQUAA4IBjwAwggGKAoIBgQDQ
# Ob9xKOcWFoqUyX3L6I8nhDdcHq3QHYEhNrYPOTYOLTiRDlHYmrjt5jABum0e5/RI
# zjgC3ks7PRcutZqWxu5fJux0zDLo7m5edMAenrQU5fAbY5lNgC3kvw188R7bn4sG
# vLULqXRTwbQ4vR2TTMu+eqzYo7GNUwG2XNO6SgYNdgeNhHw2LQ9pZrLpvHFUHnlN
# MK6jq9lRjQ2fkMi402gDm8DlikEdiCxNM38oQyFGsJoisX/lMelvtLg7C/IdoyEC
# +Fexc5THycFnTk4e2oCbuvjVCTLSodqgqlAtus1M45oFLsksIbnSQo0xEGS252Qk
# CWLntaITsFC73Z5Pzm3Baom4ch7JQknuWMWHLlUOynPYlXaU8gdTLeVPkHD3RGIE
# yl+mD2Xhgn0geRQujqgpzI5FTAQdZ6e+QKfPYEtZzf2YBGvlDaZVW7aENovWc+tP
# T+V+2lfHzf9vDIux3Ov43zADnL/dOgzWvxzOXTaGaRzRip7WHc2N1xyzIUgmZZcC
# AwEAAaNUMFIwDAYDVR0TAQH/BAIwADAOBgNVHQ8BAf8EBAMCB4AwEwYDVR0lBAww
# CgYIKwYBBQUHAwMwHQYDVR0OBBYEFGzITXJjSYgwgS3P9KNwyilzWUPxMA0GCSqG
# SIb3DQEBCwUAA4IBgQBbAiTp5FrB77e6N68jUJd2TDJrGgXjtayfi+7u9A1j7s+t
# qh6P/iuanovYdSn/uvFbf/Vv7+gBdV4z0RFeuueR18JFdayJ3ecVavyAbGbwu1jv
# 5SADg81Z0dfJraxf/ZDskpqJibuIOwZlEV0hlPahmWsIa6sAXarpFvPwFNNRW1rk
# j41gmjoCTGmcvLMnoiWFAjfZfT7AbkdblmNxjmN2GrYBByzcPZ4VKVfbz2bIcELT
# 1/xiyy2KQlPZqCxh9cNwKCjmAXBnzYFjAOQqMT+YVPJK+gvJ3Z1lLp5tgB0PTpkO
# JoJtJmW6C62qJTXdQ3wHW6tv4vxATaj5NYt3rPFm5otpIML/DBc1gbYrnIb+zvJE
# jkBXiwauPnkOzLa2xvumKZQBcuUzfsvWnHhHxwnutOKKZZSMuWGpBovqnXdVxJex
# AGsLCo2xZHqFBBb/jW+FXSevRE+tR1H30d9I2hPsB6KigTQeeedeUiZFXsS7uiDm
# Qi7hHUBnAmxyR8nnIOwxggKVMIICkQIBATBfMEcxLTArBgNVBAMMJEZDZ3Vlc3Rz
# eXMgaW5zdGFsbGVyIChGUkMgVGVhbSA4ODA2KTEWMBQGA1UECgwNRlJDIFRlYW0g
# ODgwNgIUJZxgPe83lv+3u1hqraX82cFRy0wwDQYJYIZIAWUDBAIBBQCggYgwGQYJ
# KoZIhvcNAQkDMQwGCisGAQQBgjcCAQQwHAYJKoZIhvcNAQkFMQ8XDTI2MTIwNDIx
# MjYxMFowHAYKKwYBBAGCNwIBCzEOMAwGCisGAQQBgjcCARUwLwYJKoZIhvcNAQkE
# MSIEIN0VOpYE6xS1li9jtLBNACCicc+jVlAHJiybMQz8uM/SMA0GCSqGSIb3DQEB
# AQUABIIBgCSjN+pE9NinJjbMRvcpBg9Ui4fOpL+VwZROIUlgDAKHgEQJ+E6op7JM
# GZCQrxezlxWb5ZhJI6dX/0lCaLwN+DshpaqUlin8vaJkIAfIRvgdzXnD9g9HjiBT
# HBoBu59LoM4SP0gcBjnvIEv6Z5dMjkQ7s+qjXHL64EK2hXRtbIJ+1/mbWuKeCNIn
# GIyaR70xsAlUiuCK7XR5Ql0JaRr8vGw+rJTh3Zo/y2IEXrA9S4x4F8OPrGZ4oYeS
# B4Iihg7im2FgO5eSxBetZLdMrnEqSFWBHJnC/zYEKbwthxrEqm4nxcobJ3RSE/ZM
# 80GmMlFyWI4mn9JGiB0Kin8TVSLQ2aT98M/dafGv37SR87T46YnAgAdqh5dlKaK+
# 6svxwWbZXmIDQLmkCtZ7VlTvgnKBlDkBu0c69DB2blJYk0WnIXRWCecvyr+5eHEL
# DmIE0meoH+f9VynvgAF/QzJxegVC/m8q3JfQTA2ChRP8q9gGXimz+vUbw/4ReRgl
# uCbgIUYH1w==
# SIG # End signature block
