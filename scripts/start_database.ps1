$ErrorActionPreference = "Stop"

$distro = "Ubuntu-24.04"

Write-Host "Starting Healthcare AI Agent database session..."

$session = Start-Process `
    -FilePath "wsl.exe" `
    -ArgumentList @("-d", $distro, "--", "sleep", "infinity") `
    -WindowStyle Hidden `
    -PassThru

Start-Sleep -Seconds 2

if ($session.HasExited) {
    throw "WSL session exited unexpectedly."
}

Write-Host "WSL session started."
Write-Host "Process ID: $($session.Id)"
Write-Host "Database host: 127.0.0.1"
Write-Host "Database port: 8766"
