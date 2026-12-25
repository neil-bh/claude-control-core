# Runs on the owner's Windows laptop, in a visible PowerShell window he starts himself. Starts the Android Auto
# Desktop Head Unit (windowed) and passes console commands (tap X Y, dpad ..., screenshot FILE.png) from
# 127.0.0.1:5278 to its stdin, so the server can drive it through an SSH port forward. Ctrl+C or closing the
# window ends it; the listener is loopback only; nothing is installed or left behind (it removes the adb forward).
param([string]$Config = 'default_wide.ini', [int]$Port = 5278)
$sdk = 'C:\Users\owner\Downloads\Android_SDK'
$dhu = "$sdk\extras\google\auto\desktop-head-unit.exe"
& "$sdk\platform-tools\adb.exe" forward tcp:5277 tcp:5277 | Out-Null
$psi = New-Object System.Diagnostics.ProcessStartInfo $dhu, "-c `"$sdk\extras\google\auto\config\$Config`""
$psi.UseShellExecute = $false; $psi.RedirectStandardInput = $true
$p = [System.Diagnostics.Process]::Start($psi)
$l = New-Object System.Net.Sockets.TcpListener ([System.Net.IPAddress]::Loopback), $Port
$l.Start()
Write-Host "Head unit running. Console commands accepted on 127.0.0.1:$Port. Ctrl+C to stop."
try {
  while (-not $p.HasExited) {
    if ($l.Pending()) {
      $c = $l.AcceptTcpClient(); $r = New-Object System.IO.StreamReader($c.GetStream())
      while (($line = $r.ReadLine()) -ne $null) { $p.StandardInput.WriteLine($line); $p.StandardInput.Flush() }
      $c.Close()
    } else { Start-Sleep -Milliseconds 150 }
  }
} finally {
  $l.Stop(); if (-not $p.HasExited) { $p.Kill() }
  & "$sdk\platform-tools\adb.exe" forward --remove tcp:5277 | Out-Null
}
