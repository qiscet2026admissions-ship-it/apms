<#
Prepares this server for emergency lockdown (DEPLOY.md, BR-329). Run it from an elevated PowerShell window.
psql asks for the PostgreSQL administrator password; this script never sees it.

  .\setup.ps1                 Everything: database login, protected folder, certificate, Nginx, firewall, service.
  .\setup.ps1 -DatabaseOnly   Repair: gives APMS's database login a new password. An emergency lock stays on.

Safe to run again. Restart the APMS service afterwards. undo.ps1 reverses it.
#>
param(
    [switch]$DatabaseOnly,
    [switch]$SkipServer,  # rehearsal: leave Windows services and the firewall alone
    [string]$Root = 'C:\apm\data\lockdown',
    [string]$Psql = 'C:\Program Files\PostgreSQL\17\bin\psql.exe',
    [int]$Port = 5432,
    [string]$Database = 'apms',
    [string]$Ordinary = 'apms',
    [string]$Address = '10.10.10.38',
    [int]$HttpsPort = 443,
    [string]$Upstream = '127.0.0.1:8000',
    [string]$StaticRoot = 'C:/apm/data/static/',
    [string]$NginxConf,  # default: the file the Nginx service reads
    [string]$OpenSsl = 'C:\Program Files\Git\usr\bin\openssl.exe'
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not $SkipServer) { Assert-Elevated }
if (-not $NginxConf) { $NginxConf = Get-NginxConf }

function Set-DatabaseLogin {
    $bytes = New-Object byte[] 32
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($bytes)
    $random.Dispose()
    $password = -join ($bytes | ForEach-Object { $_.ToString('x2') })
    $login = "${Ordinary}_service"
    $sql = Join-Path $Root 'login.sql'
    # The login acts as the ordinary one, so new tables keep their owner; its only extra right is to change that login.
    Write-Text $sql @"
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
BEGIN;
DO `$`$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$login') THEN CREATE ROLE "$login"; END IF;
END `$`$;
ALTER ROLE "$login" LOGIN CREATEROLE NOSUPERUSER PASSWORD '$password';
GRANT "$Ordinary" TO "$login" WITH ADMIN TRUE, INHERIT TRUE, SET TRUE;
ALTER ROLE "$login" SET role TO '$Ordinary';
COMMIT;
"@
    try {
        & $Psql -X -q -v ON_ERROR_STOP=1 -h localhost -p $Port -U postgres -d $Database -f $sql
        if ($LASTEXITCODE) { throw 'PostgreSQL refused the change. Nothing in the database was changed.' }
    } finally {
        Remove-Item -LiteralPath $sql -Force
    }
    Write-Text (Join-Path $Root 'database-url') "postgres://${login}:$password@localhost:$Port/$Database"
    Write-Host "Database login $login is ready."
}

function New-Certificate {
    # A certificate authority made for this one certificate. Its key is deleted, so devices that trust it are not
    # exposed to anything else signed with it.
    $tls = Join-Path $Root 'tls'
    New-Item -ItemType Directory -Force $tls | Out-Null
    $config = Join-Path $tls 'openssl.cnf'
    Write-Text $config @"
[req]
distinguished_name = name
[name]
[authority]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign
subjectKeyIdentifier = hash
[server]
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = IP:$Address
"@
    $days = 825  # the longest iPhones accept
    Push-Location $tls
    try {
        Invoke-OpenSsl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -keyout authority.key -out apms-certificate.crt -days $days -subj "/CN=APMS $Address" -config openssl.cnf -extensions authority
        Invoke-OpenSsl req -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -keyout server.key -out server.csr -subj "/CN=$Address" -config openssl.cnf
        Invoke-OpenSsl x509 -req -in server.csr -CA apms-certificate.crt -CAkey authority.key -set_serial 1 -out server.crt -days $days -extfile openssl.cnf -extensions server
    } finally {
        Remove-Item authority.key, server.csr, openssl.cnf -Force -ErrorAction SilentlyContinue
        Pop-Location
    }
    Write-Host "Certificate made. Install $tls\apms-certificate.crt on each device the Admin uses."
}

function Invoke-OpenSsl {
    # openssl reports progress on stderr, which PowerShell 5.1 would treat as a failure.
    $ErrorActionPreference = 'Continue'
    $said = & $OpenSsl @args 2>&1
    if ($LASTEXITCODE) { throw "openssl failed: $said" }
}

function Set-Nginx {
    $folder = $Root -replace '\\', '/'
    Write-Text (Join-Path $Root 'https.conf') @"
server {
  listen $HttpsPort ssl;
  ssl_certificate $folder/tls/server.crt;
  ssl_certificate_key $folder/tls/server.key;
  ssl_protocols TLSv1.2 TLSv1.3;
  # The public ngrok link arrives from this machine, and only through the http address.
  deny 127.0.0.1; allow 10.0.0.0/8; allow 172.16.0.0/12; allow 192.168.0.0/16; deny all;
  location /static/ { alias $StaticRoot; expires 1y; access_log off; }
  location / {
    proxy_pass http://$Upstream;
    proxy_set_header Host `$host;
    proxy_set_header X-Forwarded-For `$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto `$scheme;
    proxy_read_timeout 150s;
  }
}
"@
    $include = "  include $folder/https.conf;"
    $text = [IO.File]::ReadAllText($NginxConf)
    if (-not $text.Contains($include)) {
        Copy-Item -LiteralPath $NginxConf (Join-Path $Root 'nginx.conf.before') -Force
        $end = $text.TrimEnd().LastIndexOf('}')
        Write-Text $NginxConf ($text.Substring(0, $end) + "$include`r`n}`r`n")
    }
}

New-ProtectedFolder $Root -Rehearsal:$SkipServer
Set-DatabaseLogin
if ($DatabaseOnly) {
    Write-Host 'Restart the APMS service to use the new password.'
    return
}
if (-not (Test-Path (Join-Path $Root 'tls\server.crt'))) { New-Certificate }
Set-Nginx
if ($SkipServer) { return }

$nginx = Get-ServiceSettings 'APMS-Nginx'
$ErrorActionPreference = 'Continue'
$said = & $nginx.Application -t -p $nginx.AppDirectory -c $NginxConf 2>&1
$failed = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
if ($failed) {
    Copy-Item (Join-Path $Root 'nginx.conf.before') $NginxConf -Force
    throw "Nginx refused the new settings, so the old ones were put back: $said"
}
if (-not (Get-NetFirewallRule -DisplayName 'APMS HTTPS' -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName 'APMS HTTPS' -Direction Inbound -Protocol TCP -LocalPort $HttpsPort -Action Allow | Out-Null
}
# Without the first two, waitress drops the header that says a request came over https.
Set-ServiceArguments @('--trusted-proxy=127.0.0.1', '--trusted-proxy-headers=x-forwarded-proto')
Set-ServiceVariable 'APMS_LOCKDOWN_ROOT' $Root
Set-ServiceVariable 'APMS_DATABASE_URL_FILE' (Join-Path $Root 'database-url')
Write-Host 'Ready. Restart APMS-Nginx and APMS to start using it.'
