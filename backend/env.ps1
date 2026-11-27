$settingsPath = Join-Path $PSScriptRoot 'apms.env'
Get-Content -LiteralPath $settingsPath -Encoding UTF8 -ErrorAction Stop |
    Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*\s*=' } |
    ForEach-Object {
        $name, $value = $_ -split '=', 2
        [Environment]::SetEnvironmentVariable($name.Trim(), $value.Trim(), 'Process')
    }
