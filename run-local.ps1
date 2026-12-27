# Launch the local Windows development instance with its own Python and signing key.
param([switch]$Check)

$ErrorActionPreference = 'Stop'
$python = Join-Path $env:LOCALAPPDATA 'water-billing-runtime-52\Scripts\python.exe'
$keyFile = Join-Path $env:LOCALAPPDATA 'MahayahayWaterBilling\local-signing-key.dpapi'
foreach ($path in @($python, $keyFile, (Join-Path $PSScriptRoot 'db.sqlite3'))) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Missing local prerequisite: $path. Check the local setup before continuing."
    }
}

$protectedKey = Get-Content -LiteralPath $keyFile | ConvertTo-SecureString
$localSettings = @{
    DJANGO_SETTINGS_MODULE = 'water_billing_system.settings'
    DJANGO_SECRET_KEY = [System.Net.NetworkCredential]::new('', $protectedKey).Password
    DJANGO_ALLOWED_HOSTS = '127.0.0.1,localhost'
    DJANGO_DEBUG = '1'
    TWILIO_ACCOUNT_SID = $null
    TWILIO_AUTH_TOKEN = $null
    TWILIO_PHONE_NUMBER = $null
}

$previous = @{}
Push-Location -LiteralPath $PSScriptRoot
try {
    foreach ($name in $localSettings.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $localSettings[$name], 'Process')
    }
    if ($Check) {
        & $python -E -s -B manage.py check
    } else {
        & $python -E -s -B manage.py runserver 127.0.0.1:8000 --noreload
    }
    if ($LASTEXITCODE -ne 0) { throw 'Django exited with an error.' }
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
    Pop-Location
}
