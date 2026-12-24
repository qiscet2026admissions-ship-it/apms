<#
Limits who can open and change the APMS folder: Windows administrators, the services and one named account.

  .\permissions.ps1                         Lists who has access now and who would lose it. Changes nothing.
  .\permissions.ps1 -Apply                  Saves the present permissions and applies the new ones.
  .\permissions.ps1 -Apply -Keep <SID>,...  Also keeps these accounts' access.
  .\permissions.ps1 -Undo                   Puts the saved permissions back.
#>
param(
    [switch]$Apply,
    [switch]$Undo,
    [string[]]$Keep = @(),
    [string]$Folder = 'C:\apm',
    [string]$Account = "$env:COMPUTERNAME\WebConfig",
    [string]$Saved = 'C:\ProgramData\apms-permissions.txt'
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')
$item = Get-Item -LiteralPath $Folder
$accountSid = (New-Object Security.Principal.NTAccount $Account).Translate([Security.Principal.SecurityIdentifier]).Value
$stay = @('S-1-5-18', 'S-1-5-32-544', $accountSid) + $Keep

function Get-Name($Sid) {
    try { $Sid.Translate([Security.Principal.NTAccount]).Value } catch { "$($Sid.Value) (no account with this number on this server)" }
}

if ($Undo) {
    Assert-Elevated
    $old = New-Object Security.AccessControl.DirectorySecurity
    $old.SetSecurityDescriptorSddlForm([IO.File]::ReadAllText($Saved), 'Access')
    $item.SetAccessControl($old)
    Remove-Item -LiteralPath $Saved
    Write-Host "Permissions of $Folder are back to what they were."
    return
}

$rules = $item.GetAccessControl('Access').GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
$sids = $rules | ForEach-Object { $_.IdentityReference } | Sort-Object Value -Unique
foreach ($sid in $sids) {
    [pscustomobject]@{
        Account = Get-Name $sid
        After   = if ($sid.Value -in $stay) { 'keeps access' } else { 'loses access' }
    }
}
if (-not $Apply) { return }

Assert-Elevated
if (Test-Path $Saved) { throw "$Saved already exists. Run -Undo first, or move that file away." }
Write-Text $Saved $item.GetAccessControl('Access').GetSecurityDescriptorSddlForm('Access')
# One replacement instead of icacls edits: icacls cannot remove accounts that no longer exist on the server.
$new = New-Object Security.AccessControl.DirectorySecurity
$new.SetAccessRuleProtection($true, $false)
foreach ($sid in $stay) {
    $right = if ($sid -in $Keep) { 'Modify' } else { 'FullControl' }
    $who = New-Object Security.Principal.SecurityIdentifier $sid
    $new.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule $who, $right, 'ContainerInherit, ObjectInherit', 'None', 'Allow'))
}
$item.SetAccessControl($new)
Write-Host "Done. -Undo puts the old permissions back from $Saved."
