<#
Installs the converter that turns Office files into PDFs for the in-app viewer (DEPLOY.md). Install LibreOffice first,
then run this from an elevated PowerShell window. Restart the APMS service afterwards. undo.ps1 reverses it.

The converter opens students' files, so it runs as its own Windows account, which may use the exchange folder only: it
is denied the APMS folder and the firewall keeps LibreOffice off the network. Safe to run again.
#>
param(
    [string]$Root = 'C:\ProgramData\apms-preview',
    [string]$Office = 'C:\Program Files\LibreOffice\program',
    [string]$Apms = 'C:\apm'
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\lockdown\common.ps1')
Assert-Elevated
$name = 'APMS-Preview'
$python = Join-Path $Office 'python.exe'
$soffice = Join-Path $Office 'soffice.exe'
foreach ($needed in $python, $soffice) {
    if (-not (Test-Path -LiteralPath $needed)) { throw "$needed was not found. Install LibreOffice first." }
}
$nssm = (Get-CimInstance Win32_Service -Filter "Name='APMS'").PathName.Trim('"')

function Invoke-Checked($Program, [string[]]$Words) {
    & $Program $Words | Out-Null
    if ($LASTEXITCODE) { throw "$Program $($Words[0..1] -join ' ') failed with code $LASTEXITCODE." }
}

if (Get-Service $name -ErrorAction SilentlyContinue) {
    Stop-Service $name
} else {
    Invoke-Checked $nssm @('install', $name, $python)
}
# A virtual account: Windows makes it for this service and there is no password to keep.
Invoke-Checked 'sc.exe' @('config', $name, 'obj=', "NT SERVICE\$name")
$sid = (New-Object Security.Principal.NTAccount "NT SERVICE\$name").Translate([Security.Principal.SecurityIdentifier]).Value

New-ProtectedFolder $Root
Copy-Item (Join-Path $PSScriptRoot 'converter.py') $Root
Invoke-Checked 'icacls.exe' @($Root, '/grant', "*${sid}:(OI)(CI)RX")
foreach ($folder in 'inbox', 'work', 'outbox') {
    $path = Join-Path $Root $folder
    New-Item -ItemType Directory -Force $path | Out-Null
    # It may change what is inside, but not replace the folder itself with a link to somewhere else.
    Invoke-Checked 'icacls.exe' @($path, '/grant', "*${sid}:(OI)(CI)(IO)M", "*${sid}:(RX,WD,AD)")
}
Invoke-Checked 'icacls.exe' @($Apms, '/deny', "*${sid}:(OI)(CI)F")

$key = Get-ServiceKey $name
Set-ItemProperty $key Application $python
Set-ItemProperty $key AppDirectory $Root
Set-ItemProperty $key AppParameters "`"$Root\converter.py`" `"$Root`" `"$soffice`""
Set-ItemProperty $key AppStderr "$Root\outbox\converter.log"

Get-NetFirewallRule -Group $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
foreach ($program in 'soffice.exe', 'soffice.bin', 'python.exe', 'python-core-*\bin\python.exe') {
    foreach ($file in Get-Item (Join-Path $Office $program)) {
        New-NetFirewallRule -DisplayName "$name $($file.Name)" -Group $name -Direction Outbound -Action Block `
            -Program $file.FullName | Out-Null
    }
}

# Rules do nothing on a network type whose firewall is off.
$off = Get-NetFirewallProfile | Where-Object { -not $_.Enabled }
if ($off) { Write-Warning "Windows Firewall is off for: $($off.Name -join ', '). On those networks the converter is NOT kept off the network." }

Set-Service $name -StartupType Automatic
Start-Service $name
Set-ServiceVariable 'APMS_PREVIEW_EXCHANGE' $Root
Write-Host "$name is running. Restart the APMS service to start using it."
