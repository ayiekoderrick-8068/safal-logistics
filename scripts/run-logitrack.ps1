# Installs what LogiTrack needs, sets it up, starts it and opens it in the browser.
# Safe to run again: later runs just update and start the app.
$ErrorActionPreference = 'Stop'

function Step($text) { Write-Host "`n== $text ==" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed. Copy the messages above and send them to Claude." } }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}
function Need($command, $package) {
    if (Get-Command $command -ErrorAction SilentlyContinue) { return }
    Step "Installing $package"
    winget install --id $package -e --accept-package-agreements --accept-source-agreements
    Refresh-Path
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) {
        throw "$package was installed. Restart the computer, then run this script again."
    }
}

try {
    Step 'Checking tools'
    Need git Git.Git
    Need uv astral-sh.uv
    Need node OpenJS.NodeJS.LTS
    Need docker Docker.DockerDesktop

    Step 'Starting Docker Desktop'
    docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        $exe = "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
        if (Test-Path $exe) { Start-Process $exe }
        Write-Host 'Waiting for Docker. Accept any questions in its window.'
        $tries = 0
        do {
            Start-Sleep 5
            docker info *> $null
            $tries++
        } while ($LASTEXITCODE -ne 0 -and $tries -lt 60)
        if ($LASTEXITCODE -ne 0) { throw 'Docker Desktop did not start. Open it, wait until it says it is running, then run this script again.' }
    }

    Step 'Getting the app'
    $app = Join-Path $HOME 'safal-logistics'
    if (Test-Path $app) {
        Set-Location $app
        git checkout main; Check 'Switching to main'
        git pull; Check 'Updating the app'
    } else {
        git clone https://github.com/ayiekoderrick-8068/safal-logistics.git $app; Check 'Downloading the app'
        Set-Location $app
    }

    if (-not (Test-Path .env)) {
        Step 'Creating the settings file'
        $password = uv run --no-project python -c "import secrets; print(secrets.token_hex(16))"; Check 'Creating a password'
        $secret = uv run --no-project python -c "import secrets; print(secrets.token_urlsafe(48))"; Check 'Creating a key'
        (Get-Content .env.example) -replace 'LOGITRACK_JWT_SECRET=change-me', "LOGITRACK_JWT_SECRET=$secret" -replace 'change-me', $password |
            Set-Content .env -Encoding ascii
    }

    Step 'Starting the database'
    docker compose up -d --wait db; Check 'Starting the database'

    Step 'Preparing the backend'
    Set-Location "$app\backend"
    uv sync; Check 'Installing backend packages'
    uv run alembic upgrade head; Check 'Preparing the database'

    $done = "$app\backend\var\setup-done"
    if (-not (Test-Path $done)) {
        Step 'Your administrator account (username: admin)'
        Write-Host 'Choose a password of 8 or more characters with a letter, a number and a symbol.'
        Write-Host 'Nothing shows while you type it. That is normal.'
        $email = Read-Host 'Your email'
        $name = Read-Host 'Your name'
        do {
            uv run python -m app.cli create-admin --username admin --email $email --name $name
            $code = $LASTEXITCODE
            if ($code -eq 2) { $email = Read-Host 'Try again. Your email' }
        } while ($code -eq 2)   # 2 means the password or email was not accepted
        Step 'Adding demonstration data'
        uv run python -m app.cli load-sample
        New-Item -ItemType Directory -Force -Path (Split-Path $done) | Out-Null
        New-Item -ItemType File -Path $done | Out-Null
    }

    Step 'Installing website packages'
    Set-Location "$app\frontend"
    npm.cmd install; Check 'Installing website packages'

    Step 'Starting the app'
    Start-Process powershell -ArgumentList '-NoExit', '-Command', "Set-Location '$app\backend'; uv run uvicorn app.main:app --port 8090"
    Start-Process powershell -ArgumentList '-NoExit', '-Command', "Set-Location '$app\backend'; uv run python -m app.worker"
    Start-Process powershell -ArgumentList '-NoExit', '-Command', "Set-Location '$app\frontend'; npm.cmd run dev"

    $tries = 0
    do {
        Start-Sleep 2
        $tries++
        try { Invoke-WebRequest http://localhost:5190 -UseBasicParsing | Out-Null; $up = $true } catch { $up = $false }
    } while (-not $up -and $tries -lt 60)
    if (-not $up) { throw 'The website did not start. Look for errors in the three new windows.' }
    Start-Process http://localhost:5190
    Write-Host "`nLogiTrack is open in your browser. Sign in as admin." -ForegroundColor Green
    Write-Host 'Keep the three new windows open while you use it.'
} catch {
    Write-Host "`n$($_.Exception.Message)" -ForegroundColor Red
}
