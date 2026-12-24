# Shared by the lockdown server scripts.

function Assert-Elevated {
    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Run this from PowerShell opened with "Run as administrator".'
    }
}

function Write-Text($Path, $Text) {
    # No byte order mark: Nginx, psql and APMS would read it as part of the text.
    [IO.File]::WriteAllText($Path, $Text, (New-Object Text.UTF8Encoding $false))
}

function New-ProtectedFolder($Path, [switch]$Rehearsal) {
    New-Item -ItemType Directory -Force $Path | Out-Null
    # SYSTEM (the services) and Administrators, by number because the names differ between Windows languages.
    $grant = @('*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F')
    if ($Rehearsal) { $grant += "*$([Security.Principal.WindowsIdentity]::GetCurrent().User.Value):(OI)(CI)F" }
    & icacls.exe $Path /inheritance:r /grant:r $grant | Out-Null
    if ($LASTEXITCODE) { throw "The permissions of $Path could not be set." }
}

function Get-ServiceKey($Name) { "HKLM:\SYSTEM\CurrentControlSet\Services\$Name\Parameters" }

function Get-ServiceSettings($Name) { Get-ItemProperty (Get-ServiceKey $Name) }

function Get-NginxConf {
    # The service starts Nginx without naming a file, so it reads the one in its own folder.
    Join-Path (Get-ServiceSettings 'APMS-Nginx').AppDirectory 'conf\nginx.conf'
}

function Set-ServiceArguments([string[]]$Add, [string[]]$Remove = @()) {
    $key = Get-ServiceKey 'APMS'
    $now = (Get-ItemProperty $key).AppParameters
    $words = @($now -split '\s+' | Where-Object { $_ -and $_ -notin $Remove -and $_ -notin $Add })
    # Options go before the application, which is the last word.
    $words = @($words[0..($words.Count - 2)]) + @($Add) + $words[-1]
    Set-ItemProperty $key AppParameters (($words | Where-Object { $_ }) -join ' ')
}

function Set-ServiceVariable($Name, $Value) {
    # Changes one line and never prints the others, which hold secrets. An empty value removes the line.
    $key = Get-ServiceKey 'APMS'
    $lines = @((Get-ItemProperty $key).AppEnvironmentExtra | Where-Object { $_ -and $_ -notlike "$Name=*" })
    if ($Value) { $lines += "$Name=$Value" }
    Set-ItemProperty $key AppEnvironmentExtra ([string[]]$lines) -Type MultiString
}
