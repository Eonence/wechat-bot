# Build the phone app with the connection baked in, so it works right after installing.
# 编译手机 APP，并把服务器地址和访问口令写进去，装好打开就能用。
#   powershell -ExecutionPolicy Bypass -File android\build.ps1
#   powershell -ExecutionPolicy Bypass -File android\build.ps1 -Public
#
# Server: https://<TS_HOSTNAME>.<Tailnet DNS name> (the tailscale service in docker-compose.yml);
#         override with $env:APP_SERVER="https://...". Without Tailscale it is left empty and you
#         type it in the app (设置 → 手动修改连接).
# Token:  APP_TOKEN from .env. It ends up inside the APK: keep the APK to yourself.
# Name / icon: android\custom\res overrides them (see docs).  Output: wechat-bot.apk
#
# -Public: the ready-made APK attached to a GitHub release. No server or token inside (people enter
#          their own in the app), no android\custom, signed with the key in android\signing (made on
#          first use). Back that folder up: without it, later versions can't install over this one.
#          Output: wechat-bot-<version>.apk
# -Public：给 GitHub Release 用的现成安装包，不含地址、口令和 android\custom，用 android\signing 里的密钥签名
#          （第一次会自动生成）。这个文件夹要备份好，丢了以后的新版就不能覆盖安装。
param([switch]$Public)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $root "brain\VERSION") -TotalCount 1).Trim()
if ($Public) {
    $server = ""; $token = ""; $appId = "com.wechatbot.app"
    Write-Host "public build: no server, no token / 通用版：不含地址和口令"
} else {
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
}
Write-Host "app id: $appId"
Write-Host "version: $version"

docker image inspect wechat-bot-android-builder *> $null
if ($LASTEXITCODE -ne 0) {
    docker build -f (Join-Path $PSScriptRoot "builder.Dockerfile") -t wechat-bot-android-builder $PSScriptRoot
    if ($LASTEXITCODE -ne 0) { throw "building the Android build image failed" }
}
$signing = Join-Path $PSScriptRoot "signing"
if ($Public -and -not (Test-Path (Join-Path $signing "release.properties"))) {
    New-Item -ItemType Directory -Force $signing | Out-Null
    $bytes = New-Object byte[] 24
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $pw = [Convert]::ToBase64String($bytes) -replace "[^A-Za-z0-9]", ""
    docker run --rm -v "${PSScriptRoot}:/src" wechat-bot-android-builder keytool -genkeypair -noprompt `
        -keystore /src/signing/release.jks -storetype PKCS12 -alias wechat-bot -keyalg RSA -keysize 4096 `
        -validity 36500 -dname "CN=WeChat Bot" -storepass $pw -keypass $pw
    if ($LASTEXITCODE -ne 0) { throw "creating the signing key failed" }
    [IO.File]::WriteAllText((Join-Path $signing "release.properties"),
        "storeFile=release.jks`nalias=wechat-bot`npassword=$pw`n", (New-Object System.Text.UTF8Encoding $false))
    Write-Host "New signing key in $signing - back it up / 新生成了签名密钥，请备份这个文件夹"
}
# android-debug-key keeps the signing key between builds (updates install over the old app).
docker run --rm -v "${PSScriptRoot}:/src" -v android-gradle-cache:/root/.gradle -v android-debug-key:/root/.android `
    wechat-bot-android-builder gradle --no-daemon --console=plain --quiet assembleRelease `
    "-PappServer=$server" "-PappToken=$token" "-PappId=$appId" "-PappVersion=$version" `
    "-PpublicBuild=$(if ($Public) { 'true' } else { 'false' })"
if ($LASTEXITCODE -ne 0) { throw "gradle build failed" }

$apk = Join-Path $root $(if ($Public) { "wechat-bot-$version.apk" } else { "wechat-bot.apk" })
Copy-Item (Join-Path $PSScriptRoot "app\build\outputs\apk\release\app-release.apk") $apk -Force
Write-Host "APK: $apk"
