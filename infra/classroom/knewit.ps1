param(
    [ValidateSet('Start','Stop','Status','Diagnostics','Reconcile','CollectStatic','CheckConfig')]
    [string]$Action = 'Status',
    [ValidateSet('Local','Mesh','Lan')][string]$Mode = 'Local',
    [string]$MeshHost,
    [string]$MeshPeer,
    [string]$LanHost,
    [string]$LanPeer
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$runtime = Join-Path $repo '.knewit-runtime'
$state = Join-Path $runtime 'daphne.json'
$bin = Join-Path $env:LOCALAPPDATA 'Programs/DockerDesktop/resources/bin'
if (Test-Path -LiteralPath $bin) { $env:Path = "$bin;$env:Path" }
if (!(Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker CLI not found.' }
$compose = @('compose', '--project-directory', $PSScriptRoot)
$launcher = Join-Path $PSScriptRoot 'start-demo-daphne.ps1'
$databaseGuard = @'
from django.db import connection

with connection.cursor() as cursor:
    cursor.execute('SELECT current_database()')
    if cursor.fetchone()[0] != 'knewit_demo':
        raise RuntimeError('Unexpected database')
'@

function Get-OwnedLauncher {
    if (!(Test-Path -LiteralPath $state)) { return }
    $saved = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
    $proc = Get-Process -Id $saved.id -ErrorAction SilentlyContinue
    if ($proc -and $proc.StartTime.ToUniversalTime().Ticks.ToString() -eq $saved.started) { return $proc }
}

function Assert-MeshIP([string]$Address) {
    if ($Address -notmatch '^100\.(9[6-9]|10[0-9]|11[01])\.\d{1,3}\.\d{1,3}$') {
        throw 'Expected an IPv4 address in 100.96.0.0/12.'
    }
    if ([ipaddress]::Parse($Address).ToString() -ne $Address) { throw 'Use canonical IPv4 notation.' }
}

function Assert-PilotFirewall([string]$HostAddress, [string]$PeerAddress, [string]$Adapter, [string]$RuleScope) {
    if (!(Get-NetIPAddress -InterfaceAlias $Adapter -AddressFamily IPv4 -IPAddress $HostAddress -ErrorAction SilentlyContinue)) {
        throw 'The confirmed pilot host address is missing on the expected interface.'
    }
    $profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
    if ($profiles.Count -ne 3 -or @($profiles | Where-Object { $_.Enabled -ne 'True' -or $_.DefaultInboundAction -eq 'Allow' }).Count) {
        throw 'Windows Firewall must be enabled on every profile with inbound traffic blocked by default.'
    }
    foreach ($protocol in @('TCP','UDP')) {
        $rule = Get-NetFirewallRule -PolicyStore ActiveStore -Name "KnewIT-$RuleScope-Pilot-$protocol"
        $address = $rule | Get-NetFirewallAddressFilter
        $port = $rule | Get-NetFirewallPortFilter
        $interface = $rule | Get-NetFirewallInterfaceFilter
        $expectedPorts = if ($protocol -eq 'TCP') { '443,7881,8443' } else { '50000-50100' }
        if ($rule.Enabled -ne 'True' -or $rule.Direction -ne 'Inbound' -or $rule.Action -ne 'Allow' -or
            ($address.LocalAddress -join ',') -notin @($HostAddress, "$HostAddress/32") -or
            ($address.RemoteAddress -join ',') -notin @($PeerAddress, "$PeerAddress/32") -or
            ($interface.InterfaceAlias -join ',') -ne $Adapter -or
            $port.Protocol -ne $protocol -or (($port.LocalPort | Sort-Object) -join ',') -ne $expectedPorts) {
            throw "The active $protocol firewall rule does not match this pilot."
        }
    }
}

$publicHost = 'localhost'
$bind = '127.0.0.1'
if ($Mode -eq 'Mesh') {
    Assert-MeshIP $MeshHost
    $publicHost = $MeshHost
    $bind = $MeshHost
    if ($Action -eq 'Start') {
        Assert-MeshIP $MeshPeer
        if ($MeshPeer -eq $MeshHost) { throw 'The peer must be a separate registered device.' }
        Assert-PilotFirewall $MeshHost $MeshPeer CloudflareWARP Mesh
    }
} elseif ($Mode -eq 'Lan') {
    if ($LanHost -notmatch '^192\.168\.0\.\d{1,3}$' -or
        [ipaddress]::Parse($LanHost).ToString() -ne $LanHost -or
        !(Get-NetIPAddress -InterfaceAlias Wi-Fi -AddressFamily IPv4 -IPAddress $LanHost -ErrorAction SilentlyContinue)) {
        throw 'Use the host IPv4 assigned to Wi-Fi on the pilot subnet.'
    }
    $publicHost = $LanHost
    $bind = $LanHost
    if ($Action -eq 'Start') {
        if ($LanPeer -notmatch '^192\.168\.0\.\d{1,3}$' -or
            [ipaddress]::Parse($LanPeer).ToString() -ne $LanPeer -or
            $LanPeer -in @($LanHost,'192.168.0.0','192.168.0.255')) {
            throw 'Use the confirmed phone IPv4 on the pilot subnet.'
        }
        Assert-PilotFirewall $LanHost $LanPeer Wi-Fi Lan
    }
} elseif ($MeshHost -or $MeshPeer -or $LanHost -or $LanPeer) {
    throw 'Use the matching pilot mode with pilot addresses.'
}

function Assert-ComposeBindings {
    $json = & docker @compose config --format json
    if ($LASTEXITCODE) { throw 'Compose configuration is invalid.' }
    $config = ($json | Out-String | ConvertFrom-Json)
    $expected = @{
        'redis/6379/tcp' = '127.0.0.1/6379'
        'caddy/7880/tcp' = '127.0.0.1/7880'
        'caddy/443/tcp' = "$bind/443"
        'caddy/8443/tcp' = "$bind/8443"
        'livekit/7881/tcp' = "$bind/7881"

    }
    foreach ($udpPort in 50000..50100) {
        $expected["livekit/$udpPort/udp"] = "$bind/$udpPort"
    }
    foreach ($service in $config.services.PSObject.Properties) {
        foreach ($port in $service.Value.ports) {
            $key = "$($service.Name)/$($port.target)/$($port.protocol)"
            $binding = "$($port.host_ip)/$($port.published)"
            if ($expected[$key] -ne $binding) { throw "Unexpected port binding: $key $binding" }
            $expected.Remove($key)
            if ($port.protocol -ne 'udp') { Write-Output "$key $binding" }
        }
    }
    if ($expected.Count) { throw 'Required published ports are missing.' }
    Write-Output "livekit/50000-50100/udp $bind/50000-50100"
}

$settings = @{
    PUBLIC_HOST = $publicHost
    BIND_ADDRESS = $bind
    RTC_NODE_IP = $bind
    RTC_USE_EXTERNAL_IP = 'false'
    DJANGO_UPSTREAM = 'host.docker.internal:8000'
}
$savedEnv = @{}
try {
    foreach ($key in $settings.Keys) {
        $savedEnv[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        [Environment]::SetEnvironmentVariable($key, $settings[$key], 'Process')
    }
    switch ($Action) {
        'Start' {
            $env:DB_NAME = 'knewit_demo'
            $python = Join-Path $repo '.venv/Scripts/python.exe'
            Push-Location $repo
            try {
                & $python manage.py shell --settings=knewitproject.settings -c $databaseGuard
                if ($LASTEXITCODE) { throw 'Database guard failed.' }
            } finally { Pop-Location }
            & $launcher -PrepareOnly
            Assert-ComposeBindings
            if (Get-OwnedLauncher) {
                $saved = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
                $runningHost = if ($saved.publicHost) { $saved.publicHost } else { 'localhost' }
                if ($runningHost -ne $publicHost) { throw 'Stop the current classroom before switching modes.' }
            }
            if (!(Get-OwnedLauncher)) {
                if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
                    throw 'Port 8000 already has a listener. Stop the manually launched server first.'
                }
                $null = New-Item -ItemType Directory -Path $runtime -Force
                $argsForLauncher = @('-NoProfile','-File',('"{0}"' -f $launcher), '-PublicHost', $publicHost)
                $powerShellExe = (Get-Process -Id $PID).Path

                $child = Start-Process -FilePath $powerShellExe -ArgumentList $argsForLauncher -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtime 'daphne.out') -RedirectStandardError (Join-Path $runtime 'daphne.err')
                [IO.File]::WriteAllText($state, (@{id=$child.Id; publicHost=$publicHost; started=$child.StartTime.ToUniversalTime().Ticks.ToString()} | ConvertTo-Json))
            }
            & docker @compose up -d --wait
            if ($LASTEXITCODE) { throw 'Compose start failed. Inspect service status.' }
            if (!(Get-OwnedLauncher)) { throw 'Daphne launcher exited. See .knewit-runtime/daphne.err.' }
            & docker @compose ps
        }
        'Stop' {
            $env:DB_NAME = 'knewit_demo'
            $python = Join-Path $repo '.venv/Scripts/python.exe'
            Push-Location $repo
            try {
                $stopGuard = $databaseGuard + [Environment]::NewLine + @'
from apps.classroom.models import LessonRecording, LiveSession

active = LiveSession.objects.filter(status='active').exists()
writing = LessonRecording.objects.filter(status__in=['recording', 'processing']).exists()
if active or writing:
    raise RuntimeError('End the lesson and wait for Egress first')
'@
                & $python manage.py shell --settings=knewitproject.settings -c $stopGuard
                if ($LASTEXITCODE) { throw 'Refusing to stop while a lesson or recording is unfinished, or the demo database cannot be verified.' }
            } finally { Pop-Location }
            $owned = Get-OwnedLauncher
            if ($owned) {
                Get-CimInstance Win32_Process -Filter "ParentProcessId=$($owned.Id)" |
                    Where-Object { $_.Name -eq 'daphne.exe' -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'knewitproject.asgi') } |
                    ForEach-Object {
                        Get-CimInstance Win32_Process -Filter "ParentProcessId=$($_.ProcessId)" |
                            Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'knewitproject.asgi' } |
                            ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
                        Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue
                    }
                Stop-Process -Id $owned.Id -ErrorAction SilentlyContinue
            }
            & docker @compose stop
            if ($LASTEXITCODE) { throw 'Compose stop failed.' }
        }
        'Status' {
            & docker @compose ps
            $owned = Get-OwnedLauncher
            if ($owned) { Write-Output "Daphne launcher PID: $($owned.Id)" }
            Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
                Select-Object LocalAddress,LocalPort,OwningProcess
        }
        'Reconcile' {
            & $launcher -ReconcileOnly -PublicHost $publicHost
        }
        'CollectStatic' {
            & $launcher -CollectStaticOnly -PublicHost $publicHost
        }
        'CheckConfig' {
            & $launcher -PrepareOnly
            Assert-ComposeBindings
        }
        'Diagnostics' {
            & docker @compose config --quiet
            if ($LASTEXITCODE) { throw 'Invalid Compose configuration.' }
            & docker @compose ps --all
            $null = & docker @compose exec -T caddy wget -q -O - http://egress:8080/
            if ($LASTEXITCODE) { Write-Warning 'Egress health endpoint did not respond.' }
            else { Write-Output 'Egress: reachable' }
            Get-NetTCPConnection -LocalPort 443,6379,7880,7881,8000,8443 -State Listen -ErrorAction SilentlyContinue |
                Select-Object LocalAddress,LocalPort,OwningProcess
            $env:DB_NAME = 'knewit_demo'
            $python = Join-Path $repo '.venv/Scripts/python.exe'
            Push-Location $repo
            try {
                $recordings = Get-Item -LiteralPath (Join-Path $repo 'private_recordings') -ErrorAction SilentlyContinue
                if ($recordings -and $null -ne $recordings.PSDrive.Free) {
                    Write-Output ('Recording drive free: {0:F2} GiB' -f ($recordings.PSDrive.Free / 1GB))
                }
                $probe = $databaseGuard + [Environment]::NewLine + @'
from apps.classroom.models import LessonRecording, LiveSession

print('PostgreSQL: knewit_demo')
active_ids = list(LiveSession.objects.filter(status='active').values_list('id', flat=True))
print('Active lessons:', active_ids)
recordings = LessonRecording.objects.filter(status__in=['pending', 'recording', 'processing'])
print('Open recordings:', list(recordings.values_list('id', 'session_id', 'status')))
latest = LessonRecording.objects.order_by('-id').values_list('id', 'status').first()
print('Latest recording:', latest)
'@
                & $python manage.py shell --settings=knewitproject.settings -c $probe
                if ($LASTEXITCODE) { Write-Warning 'Demo PostgreSQL check failed.' }
                & $python -c "import urllib.request; print('HTTPS:', urllib.request.urlopen('https://$publicHost/login/', timeout=5).status)"
                if ($LASTEXITCODE) { Write-Warning 'HTTPS check failed. Check Caddy, Daphne and the current-user Caddy CA.' }
            } finally { Pop-Location }
        }
    }
} finally {
    foreach ($key in $savedEnv.Keys) {
        [Environment]::SetEnvironmentVariable($key, $savedEnv[$key], 'Process')
    }
}