# Build the phone app with the connection baked in, so it works right after installing.
# 编译手机 APP，并把服务器地址和访问口令写进去，装好打开就能用。
#   powershell -ExecutionPolicy Bypass -File android\build.ps1
#
# Server: https://<TS_HOSTNAME>.<your tailnet>.ts.net (the tailscale service in docker-compose.yml);
#         override with $env:APP_SERVER="https://...". Without Tailscale it is left empty and you
#         type it in the app (设置 → 手动修改连接).
# Token:  APP_TOKEN from .env. It ends up inside the APK: keep the APK to yourself.
# Name / icon: android\custom\res overrides them (see docs).  Output: wechat-bot.apk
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
$appId = Get-EnvValue "APP_ID" "com.wechatbot.app"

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
if ($server) { Write-Host "server: $server" } else { Write-Host "server: (none; enter it in the app)" }
Write-Host "app id: $appId"
$version = (Get-Content (Join-Path $root "brain\VERSION") -TotalCount 1).Trim()
Write-Host "version: $version"

docker image inspect wechat-bot-android-builder *> $null
if ($LASTEXITCODE -ne 0) {
    docker build -f (Join-Path $PSScriptRoot "builder.Dockerfile") -t wechat-bot-android-builder $PSScriptRoot
    if ($LASTEXITCODE -ne 0) { throw "building the Android build image failed" }
}
# android-debug-key keeps the signing key between builds (updates install over the old app).
docker run --rm -v "${PSScriptRoot}:/src" -v android-gradle-cache:/root/.gradle -v android-debug-key:/root/.android `
    wechat-bot-android-builder gradle --no-daemon --console=plain --quiet assembleRelease `
    "-PappServer=$server" "-PappToken=$token" "-PappId=$appId" "-PappVersion=$version"
if ($LASTEXITCODE -ne 0) { throw "gradle build failed" }

$apk = Join-Path $root "wechat-bot.apk"
Copy-Item (Join-Path $PSScriptRoot "app\build\outputs\apk\release\app-release.apk") $apk -Force
Write-Host "APK: $apk"
