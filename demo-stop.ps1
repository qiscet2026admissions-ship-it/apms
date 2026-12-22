# Stop the APMS demo server: the process listening on the demo port, the python launcher above it, and the
# cmd window that runs it, each found by its command line and stopped by its own id.
# It never closes windows by title and never kills a process tree. Windows Terminal hosts the demo's window and
# every PowerShell tab in one process, so either could close all of the user's terminals.
param([int]$Port = 8081)

$listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1
if (-not $listener) { exit 1 }

$id = [int]$listener.OwningProcess
while ($id) {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction SilentlyContinue
    if (-not $process) { break }
    # Only the demo's own python and cmd processes; explorer, terminals and shells are left alone.
    if ($process.Name -notin @('python.exe', 'cmd.exe')) { break }
    if ($process.CommandLine -notmatch "runserver 127\.0\.0\.1:$Port\b") { break }
    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
    $id = [int]$process.ParentProcessId
}
exit 0
