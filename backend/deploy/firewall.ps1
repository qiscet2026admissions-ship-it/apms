<#
Turns Windows Firewall on for this server without cutting off APMS or remote access.

  .\firewall.ps1          Lists what stays open and what is missing. Changes nothing.
  .\firewall.ps1 -Apply   Adds what is missing and turns the firewall on. It turns itself off again after
                          15 minutes unless -Keep is run, so a mistake cannot lock anyone out for long.
  .\firewall.ps1 -Keep    Confirms that APMS opened from another computer: the firewall stays on.
  .\firewall.ps1 -Undo    Puts the firewall back to how it was before -Apply.

Everything but the plain list needs PowerShell opened as administrator. Outgoing connections stay allowed, except the
Office converter's (preview\setup.ps1). Rules never apply between programs on this computer.
#>
param([switch]$Apply, [switch]$Keep, [switch]$Undo, [int]$Minutes = 15)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lockdown\common.ps1')
$task = 'APMS firewall safety'
$saved = 'C:\ProgramData\apms-firewall.txt'
$needed = @(
    @{ Name = 'APMS HTTP'; Port = 80; Use = 'APMS' }
    @{ Name = 'APMS HTTPS'; Port = 443; Use = 'APMS, secure address and lockdown page' }
    @{ Name = 'Remote Desktop - User Mode (TCP-In)'; Port = 3389; Use = 'Remote Desktop' }
)

function Test-Open($Item) {
    foreach ($rule in Get-NetFirewallRule -DisplayName $Item.Name -ErrorAction SilentlyContinue) {
        $port = ($rule | Get-NetFirewallPortFilter)
        $from = ($rule | Get-NetFirewallAddressFilter).RemoteAddress
        if ($rule.Enabled -eq 'True' -and $rule.Direction -eq 'Inbound' -and $rule.Action -eq 'Allow' -and
            $rule.Profile -eq 'Any' -and $port.Protocol -eq 'TCP' -and $port.LocalPort -eq $Item.Port -and
            $from -eq 'Any') { return $true }
    }
    $false
}

function Restore-Profiles {
    if (-not (Test-Path $saved)) { throw "$saved was not found: this script has not turned the firewall on." }
    Set-NetFirewallProfile -Name (Get-Content $saved) -Enabled False
    Remove-Item -LiteralPath $saved
}

if ($Undo) {
    Assert-Elevated
    Restore-Profiles
    Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host 'The firewall is back to how it was.'
    return
}
if ($Keep) {
    Assert-Elevated
    if (-not (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue)) { throw 'Nothing is waiting to be kept.' }
    if (-not (Test-Path $saved)) { throw 'The time ran out and the firewall is off again. Run -Apply again.' }
    Unregister-ScheduledTask -TaskName $task -Confirm:$false
    Write-Host 'The firewall stays on.'
    return
}

foreach ($item in $needed) {
    [pscustomobject]@{ Port = $item.Port; For = $item.Use; Rule = if (Test-Open $item) { 'ready' } else { 'missing' } }
}
$off = @((Get-NetFirewallProfile | Where-Object { -not $_.Enabled }).Name)
Write-Host "Firewall off for: $(if ($off) { $off -join ', ' } else { 'none, it is on' })"
if (-not $Apply) { return }

Assert-Elevated
if (-not $off) { return }
foreach ($item in $needed | Where-Object { -not (Test-Open $_) }) {
    New-NetFirewallRule -DisplayName $item.Name -Group 'APMS server' -Direction Inbound -Protocol TCP `
        -LocalPort $item.Port -Action Allow | Out-Null
}
Write-Text $saved ($off -join "`r`n")
# The way back is in place before the firewall goes on. It survives a closed window and a restart.
$back = "Set-NetFirewallProfile -Name $($off -join ',') -Enabled False; Remove-Item '$saved'"
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -NonInteractive -Command `"$back`""
$at = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes($Minutes)
$options = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName $task -Action $action -Trigger $at -Settings $options -User 'S-1-5-18' `
    -RunLevel Highest -Force | Out-Null
Set-NetFirewallProfile -Name $off -Enabled True -DefaultInboundAction Block -DefaultOutboundAction Allow -LogBlocked True
Write-Host "The firewall is on until $((Get-Date).AddMinutes($Minutes).ToString('HH:mm')). Open APMS from another computer, then run -Keep."
