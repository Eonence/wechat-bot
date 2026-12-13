# Print the login link for the web app (iPhone, or any browser on your tailnet).
# 打印网页版（iPhone 或任何连着 tailnet 的浏览器）的登录链接。
#   powershell -ExecutionPolicy Bypass -File scripts\web-link.ps1
#
# The link is https://<TS_HOSTNAME>.<your tailnet>.ts.net/#token=<APP_TOKEN>. The part after # stays in the
# browser and is never sent to a server; the link only works on devices in your tailnet. Still, it is your
# password: send it only to your own phone. Override the address with $env:APP_SERVER="https://...".
# 链接里带着访问口令，只发给自己的手机。
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $root ".env"
if (-not (Test-Path $envPath)) { throw ".env not found: run scripts\setup.ps1 first" }
$envText = [IO.File]::ReadAllText($envPath, (New-Object System.Text.UTF8Encoding $false))
function Get-EnvValue([string]$name, [string]$default = "") {
    $m = [regex]::Match($envText, "(?m)^$name=[ \t]*(.*?)[ \t]*\r?$")
    if ($m.Success -and $m.Groups[1].Value) { return $m.Groups[1].Value } else { return $default }
}
$token = Get-EnvValue "APP_TOKEN"
if (-not $token) { throw "APP_TOKEN is missing in .env: run scripts\setup.ps1 first" }

$server = $env:APP_SERVER
if (-not $server) {
    # The bot's own tailscale container knows its full name; otherwise use this computer's Tailscale.
    $saved = $ErrorActionPreference; $ErrorActionPreference = "Continue"   # no such container: not an error
    $json = try { docker exec wechat-bot-tailscale tailscale status --json 2>$null } catch { $null }
    $ok = $LASTEXITCODE -eq 0
    $ErrorActionPreference = $saved
    if ($ok -and $json) {
        $dns = ($json | Out-String | ConvertFrom-Json).Self.DNSName
        if ($dns) { $server = "https://$($dns.TrimEnd('.'))" }
    }
}
if (-not $server) {
    $tailscale = @("$env:ProgramFiles\Tailscale\tailscale.exe", "tailscale") |
        Where-Object { Get-Command $_ -ErrorAction SilentlyContinue } | Select-Object -First 1
    if ($tailscale) {
        $suffix = (& $tailscale status --json | ConvertFrom-Json).MagicDNSSuffix
        if ($suffix) { $server = "https://$(Get-EnvValue 'TS_HOSTNAME' 'wechat-bot').$suffix" }
    }
}
if (-not $server) {
    throw "can't find the bot's Tailscale address (is wechat-bot-tailscale running?): set `$env:APP_SERVER=""https://<TS_HOSTNAME>.<tailnet>.ts.net"" and run again"
}
Write-Host ""
Write-Host "  Open this on your phone (Safari on iPhone), then Share -> Add to Home Screen:"
Write-Host "  在手机上打开（iPhone 用 Safari），再点 分享 → 添加到主屏幕："
Write-Host ""
Write-Host "      $($server.TrimEnd('/'))/#token=$token"
Write-Host ""
Write-Host "  The link contains your access code: send it only to yourself. 链接里有访问口令，只发给自己。"
