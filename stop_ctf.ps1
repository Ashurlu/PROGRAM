# Stop the CTF assistant background process (listening on port 7337)
$conns = Get-NetTCPConnection -LocalPort 7337 -ErrorAction SilentlyContinue
if ($conns) {
    foreach ($c in $conns) {
        $pid = $c.OwningProcess
        $proc = Get-Process -Id $pid -ErrorAction SilentlyContinue
        if ($proc) {
            Write-Host "Stopping CTF Assistant: $($proc.Name) (PID $pid)"
            Stop-Process -Id $pid -Force
        }
    }
} else {
    Write-Host "CTF Assistant is not running on port 7337."
}
Write-Host "Done."
