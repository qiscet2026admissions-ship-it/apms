<# Install the apms.local publisher on the Windows server. See DEPLOY.md for package preparation. #>
param(
    [Parameter(Mandatory)][ipaddress[]]$Address,
    [Parameter(Mandatory)][string]$PythonHome,
    [Parameter(Mandatory)][string]$Packages
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\lockdown\common.ps1')
Assert-Elevated
$name = 'APMS-mDNS'
$root = Join-Path $env:ProgramFiles $name
$python = Join-Path $root 'python.exe'
$nssm = (Get-ItemPropertyValue 'HKLM:\SYSTEM\CurrentControlSet\Services\APMS' ImagePath).Trim('"')
$interfaces = foreach ($ip in $Address) {
    (Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ip.IPAddressToString).InterfaceAlias
}
foreach ($path in $nssm, "$PythonHome\python.exe", "$Packages\zeroconf", "$Packages\ifaddr") {
    if (-not (Test-Path -LiteralPath $path)) { throw "Missing $path" }
}

function Copy-RuntimeFolder($Source, $Destination) {
    & robocopy.exe $Source $Destination /E /XJ /R:1 /W:1 /XD __pycache__ site-packages test idlelib ensurepip | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Failed to copy $Source" }
}

$installed = Get-Service -Name $name -ErrorAction SilentlyContinue
if ($installed) {
    if ((Get-ServiceSettings $name).Application -ne $python) { throw "$name belongs to another installation." }
    Stop-Service -Name $name
}

# The server's Python is in a private user profile. Give the service its own runtime and no project dependencies.
New-Item -ItemType Directory -Path $root -Force | Out-Null
foreach ($file in 'python.exe', 'python3*.dll', 'vcruntime*.dll', 'LICENSE.txt') {
    Copy-Item -Path (Join-Path $PythonHome $file) -Destination $root -Force
}
Copy-RuntimeFolder "$PythonHome\Lib" "$root\Lib"
Copy-RuntimeFolder "$PythonHome\DLLs" "$root\DLLs"
Copy-RuntimeFolder $Packages "$root\packages"
Set-Content -LiteralPath "$root\python._pth" -Value 'Lib','DLLs','packages' -Encoding ASCII
Copy-Item -LiteralPath "$PSScriptRoot\advertise.py" -Destination $root -Force

if (-not $installed) {
    & $nssm install $name $python | Out-Null
    if ($LASTEXITCODE) { throw "Could not install $name" }
}
& sc.exe config $name obj= "NT SERVICE\$name" | Out-Null
if ($LASTEXITCODE) { throw "Could not set the account for $name" }
$key = Get-ServiceKey $name
Set-ItemProperty $key AppDirectory $root
Set-ItemProperty $key AppParameters ("-IB advertise.py " + ($Address.IPAddressToString -join ' '))

$log = Join-Path $root 'errors.log'
if (-not (Test-Path -LiteralPath $log)) { New-Item -ItemType File -Path $log | Out-Null }
& icacls.exe $log /grant "NT SERVICE\${name}:(W)" | Out-Null
if ($LASTEXITCODE) { throw "Could not grant $name access to its log." }
Set-ItemProperty $key AppStderr $log

Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -Name $name -DisplayName 'APMS multicast DNS' -Direction Inbound -Action Allow `
    -Program $python -Protocol UDP -LocalPort 5353 -RemoteAddress LocalSubnet -InterfaceAlias $interfaces | Out-Null
Set-Service -Name $name -StartupType Automatic
Start-Service -Name $name
