<#
Removes the Office converter: its service, folder, firewall rules and permissions. LibreOffice and the stored previews
stay. Run it from an elevated PowerShell window, then restart the APMS service. Office files then offer a download.
#>
param([string]$Root = 'C:\ProgramData\apms-preview', [string]$Apms = 'C:\apm')
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\lockdown\common.ps1')
Assert-Elevated
$name = 'APMS-Preview'
Set-ServiceVariable 'APMS_PREVIEW_EXCHANGE' ''
if (Get-Service $name -ErrorAction SilentlyContinue) {
    $sid = (New-Object Security.Principal.NTAccount "NT SERVICE\$name").Translate([Security.Principal.SecurityIdentifier]).Value
    & icacls.exe $Apms /remove:d "*$sid" | Out-Null
    if ($LASTEXITCODE) { throw "The rule on $Apms could not be removed." }
    Stop-Service $name
    & sc.exe delete $name | Out-Null
    if ($LASTEXITCODE) { throw "The $name service could not be removed." }
}
Get-NetFirewallRule -Group $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if (Test-Path -LiteralPath $Root) { Remove-Item -LiteralPath $Root -Recurse -Force }
Write-Host 'The converter is removed. Restart the APMS service.'
