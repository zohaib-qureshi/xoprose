<#
 XoProse - generate a local-only HTTPS certificate for LAN phone testing.
 Output: certs/xoprose-lan.pem + certs/xoprose-lan-key.pem (git-ignored, never uploaded).
 Uses mkcert if installed (recommended: phone can trust its root CA), else OpenSSL (self-signed).
 Usage: powershell -File scripts\generate_lan_cert.ps1 [-LanIp 192.168.1.20]
#>
param([string]$LanIp = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dir = Join-Path $root "certs"
New-Item -ItemType Directory -Force $dir | Out-Null
$cert = Join-Path $dir "xoprose-lan.pem"
$key = Join-Path $dir "xoprose-lan-key.pem"

if (-not $LanIp) {
  $LanIp = (Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -match '^(192\.168|10\.|172\.(1[6-9]|2\d|3[01]))' -and $_.PrefixOrigin -ne 'WellKnown' } |
    Select-Object -First 1).IPAddress
}
if (-not $LanIp) { throw "Could not detect LAN IP; pass -LanIp <address>." }
Write-Host "LAN IP: $LanIp"

if (Get-Command mkcert -ErrorAction SilentlyContinue) {
  mkcert -install
  mkcert -cert-file $cert -key-file $key $LanIp localhost 127.0.0.1 ::1
  Write-Host "mkcert root CA: $(mkcert -CAROOT)\rootCA.pem  (install on the phone to remove warnings)"
} elseif (Get-Command openssl -ErrorAction SilentlyContinue) {
  openssl req -x509 -newkey rsa:2048 -nodes -days 365 -keyout $key -out $cert `
    -subj "/CN=XoProse LAN" -addext "subjectAltName=IP:$LanIp,DNS:localhost,IP:127.0.0.1"
  Write-Host "Self-signed cert created. Accept the browser warning once on the phone."
} else {
  throw "Install mkcert (winget install FiloSottile.mkcert) or OpenSSL, then re-run."
}
Write-Host "Done: $cert"
Write-Host "Next: set XOPROSE_HTTPS=1 and run 'npm run dev' (see docs/mobile_pwa_https_and_deploy.md)."
