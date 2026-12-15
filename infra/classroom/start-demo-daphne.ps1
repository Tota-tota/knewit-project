param([switch]$PrepareOnly, [switch]$ReconcileOnly, [switch]$CollectStaticOnly, [string]$PublicHost = 'localhost')

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$recordings = (Join-Path $project 'private_recordings').Replace('\', '/')
$composeEnv = Join-Path $PSScriptRoot '.env'
$python = Join-Path $project '.venv/Scripts/python.exe'
$daphne = Join-Path $project '.venv/Scripts/daphne.exe'

function New-LocalSecret([int]$length) {
    $bytes = New-Object byte[] $length
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}

if (!(Test-Path -LiteralPath $composeEnv)) {
    $contents = @(
        "LIVEKIT_API_KEY=$(New-LocalSecret 16)"
        "LIVEKIT_API_SECRET=$(New-LocalSecret 32)"
        "REDIS_PASSWORD=$(New-LocalSecret 32)"
        'PUBLIC_HOST=localhost'
        'DJANGO_UPSTREAM=host.docker.internal:8000'
        'RTC_USE_EXTERNAL_IP=false'
        'RTC_NODE_IP=127.0.0.1'
        'BIND_ADDRESS=127.0.0.1'
        "RECORDINGS_DIR='$recordings'"
    ) -join [Environment]::NewLine
    $stream = [IO.File]::Open($composeEnv, [IO.FileMode]::CreateNew)
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($contents + [Environment]::NewLine)
        $stream.Write($bytes, 0, $bytes.Length)
    } finally {
        $stream.Dispose()
    }
}
$null = New-Item -ItemType Directory -Path $recordings -Force
if ($PrepareOnly) { return }

$local = ConvertFrom-StringData -StringData (Get-Content -LiteralPath $composeEnv -Raw)
if ($local['PUBLIC_HOST'] -ne 'localhost' -or $local['RECORDINGS_DIR'].Trim("'").Replace('\','/') -ne $recordings) {
    throw 'This launcher expects the localhost profile and the repository private_recordings path.'
}
foreach ($key in @('LIVEKIT_API_KEY', 'LIVEKIT_API_SECRET', 'REDIS_PASSWORD')) {
    if ($local[$key] -notmatch '^[a-zA-Z0-9]{16,}$' -or $local[$key] -like 'replace*') {
        throw "Set a valid $key in the ignored Compose env file."
    }
}
$env:DB_NAME = 'knewit_demo'
$env:DJANGO_SETTINGS_MODULE = 'knewitproject.settings_demo'
$env:LIVEKIT_API_KEY = $local['LIVEKIT_API_KEY']
$env:LIVEKIT_API_SECRET = $local['LIVEKIT_API_SECRET']
$env:LIVEKIT_URL = "wss://${PublicHost}:8443"
$env:LIVEKIT_INTERNAL_URL = 'http://127.0.0.1:7880'
$env:REDIS_URL = "redis://:$($local['REDIS_PASSWORD'])@127.0.0.1:6379/0"
$env:RECORDINGS_ROOT = $recordings
$env:ALLOWED_HOSTS = $PublicHost
$env:CSRF_TRUSTED_ORIGINS = "https://$PublicHost"
Push-Location $project
try {
    $databaseGuard = @'
from django.db import connection

with connection.cursor() as cursor:
    cursor.execute('SELECT current_database()')
    if cursor.fetchone()[0] != 'knewit_demo':
        raise RuntimeError('Unexpected database')
'@
    & $python manage.py shell -c $databaseGuard
    if ($LASTEXITCODE) { throw 'Could not confirm knewit_demo.' }
    if ($ReconcileOnly) {
        & $python manage.py reconcile_recordings
        if ($LASTEXITCODE) { throw 'Recording reconciliation failed.' }
        return
    }
    & $python manage.py collectstatic --noinput -v 0
    if ($LASTEXITCODE) { throw 'Static collection failed.' }
    if ($CollectStaticOnly) { return }
    & $daphne -b 127.0.0.1 -p 8000 knewitproject.asgi:application
    if ($LASTEXITCODE) { throw 'Daphne failed to start.' }
} finally {
    Pop-Location
}
