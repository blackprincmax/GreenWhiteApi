param(
    [int]$Port = 5055
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $ProjectDir ".venv\Scripts\python.exe"
$Requirements = Join-Path $ProjectDir "requirements.txt"
$AppFile = Join-Path $ProjectDir "web_app.py"
$OutLog = Join-Path $ProjectDir "server.out.log"
$ErrLog = Join-Path $ProjectDir "server.err.log"

function Test-PortInUse {
    param([int]$PortToCheck)

    $listener = $null
    try {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $PortToCheck)
        $listener.Start()
        return $false
    } catch {
        return $true
    } finally {
        if ($listener) {
            $listener.Stop()
        }
    }
}

function Find-FreePort {
    param([int]$StartPort)

    for ($candidate = $StartPort; $candidate -le ($StartPort + 30); $candidate++) {
        if (-not (Test-PortInUse -PortToCheck $candidate)) {
            return $candidate
        }
    }
    throw "No free local port found between $StartPort and $($StartPort + 30)."
}

$Port = Find-FreePort -StartPort $Port
$Url = "http://127.0.0.1:$Port/"

function Find-PythonLauncher {
    $commands = @("py", "python")
    foreach ($command in $commands) {
        $found = Get-Command $command -ErrorAction SilentlyContinue
        if ($found) {
            return $command
        }
    }
    return $null
}

function Ensure-Venv {
    Push-Location $ProjectDir
    try {
        if (-not (Test-Path -LiteralPath $PythonExe)) {
            $launcher = Find-PythonLauncher
            if (-not $launcher) {
                throw "Python is not installed. Install Python 3 first, then run this launcher again."
            }

            if ($launcher -eq "py") {
                & py -3 -m venv .venv
            } else {
                & python -m venv .venv
            }
            if (-not (Test-Path -LiteralPath $PythonExe)) {
                throw "Could not create the Python virtual environment."
            }
        }

        & $PythonExe -c "import flask, openpyxl" 2>$null
        if ($LASTEXITCODE -ne 0) {
            & $PythonExe -m pip install --upgrade pip
            & $PythonExe -m pip install -r $Requirements
        }
    } finally {
        Pop-Location
    }
}

function Find-Browser {
    $candidates = @(
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
        "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
        "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
        "$env:LOCALAPPDATA\Microsoft\Edge\Application\msedge.exe"
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }
    return $null
}

function Wait-ForServer {
    param([string]$TargetUrl)

    $deadline = (Get-Date).AddSeconds(30)
    while ((Get-Date) -lt $deadline) {
        try {
            Invoke-WebRequest -Uri $TargetUrl -UseBasicParsing -TimeoutSec 2 | Out-Null
            return
        } catch {
            Start-Sleep -Milliseconds 400
        }
    }
    throw "The SmartUP Visits server did not start in time."
}

Ensure-Venv

$server = $null
$browser = $null
$profileDir = Join-Path $env:TEMP ("SmartUPVisitsBrowser_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $profileDir -Force | Out-Null

try {
    Push-Location $ProjectDir
    $env:SMARTUP_VISITS_PORT = [string]$Port
    $server = Start-Process -FilePath $PythonExe -ArgumentList "web_app.py" -WorkingDirectory $ProjectDir -WindowStyle Hidden -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog -PassThru
    Pop-Location

    Wait-ForServer -TargetUrl $Url

    $browserExe = Find-Browser
    if ($browserExe) {
        $browserArgs = @("--user-data-dir=$profileDir", "--app=$Url", "--new-window")
        $browser = Start-Process -FilePath $browserExe -ArgumentList $browserArgs -PassThru
        Wait-Process -Id $browser.Id
    } else {
        Start-Process $Url
        Read-Host "Close the browser tab when finished, then press Enter here to stop the server"
    }
} finally {
    if ($server -and -not $server.HasExited) {
        Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $profileDir -Recurse -Force -ErrorAction SilentlyContinue
}
