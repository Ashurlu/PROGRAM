# Stop the background CTF keyboard listener
$pidFile = Join-Path $PSScriptRoot "ctf_listener.pid"

if (Test-Path $pidFile) {
    $procId = [int](Get-Content $pidFile)
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($proc) {
        Stop-Process -Id $procId -Force
        Write-Host "CTF Listener stopped (PID $procId)."
    } else {
        Write-Host "Process $procId not found (already stopped)."
    }
    Remove-Item $pidFile -ErrorAction SilentlyContinue
} else {
    Write-Host "CTF Listener is not running (no PID file found)."
}
