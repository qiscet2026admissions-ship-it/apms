<#
Reverses setup.ps1. Run it from an elevated PowerShell window, then restart APMS-Nginx and APMS.
It refuses while APMS is locked. The protected folder stays, with the passphrase, for a later setup.
#>
param(
    [switch]$SkipServer,
    [string]$Root = 'C:\apm\data\lockdown',
    [string]$Psql = 'C:\Program Files\PostgreSQL\17\bin\psql.exe',
    [int]$Port = 5432,
    [string]$Database = 'apms',
    [string]$Ordinary = 'apms',
    [string]$NginxConf  # default: the file the Nginx service reads
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not $SkipServer) { Assert-Elevated }
if (-not $NginxConf) { $NginxConf = Get-NginxConf }

$state = Join-Path $Root 'state.json'
if ((Test-Path $state) -and (Get-Content $state -Raw | ConvertFrom-Json).lock_id) {
    throw 'APMS is locked. The designated Admin must unlock it first.'
}
if (-not $SkipServer) {
    # Before the database login goes, so that the service has a login to start with.
    Set-ServiceVariable 'APMS_LOCKDOWN_ROOT' ''
    Set-ServiceVariable 'APMS_DATABASE_URL_FILE' ''
    Set-ServiceArguments @() @('--trusted-proxy=127.0.0.1', '--trusted-proxy-headers=x-forwarded-proto')
    Restart-Service APMS
}
$include = "  include $($Root -replace '\\', '/')/https.conf;"
Write-Text $NginxConf ([IO.File]::ReadAllText($NginxConf).Replace("$include`r`n", ''))
$login = "${Ordinary}_service"
$sql = "ALTER ROLE ""$Ordinary"" LOGIN; DROP ROLE IF EXISTS ""$login"";"
$sql | & $Psql -X -q -v ON_ERROR_STOP=1 -h localhost -p $Port -U postgres -d $Database -f -
if ($LASTEXITCODE) { throw "The database login $login was not removed." }
if (-not $SkipServer) { Remove-NetFirewallRule -DisplayName 'APMS HTTPS' -ErrorAction SilentlyContinue }
Write-Host 'Lockdown is no longer set up on this server.'
