# Make someone an owner without the phone app: prints a one-time code (valid 10 minutes);
# the new owner sends "绑定 <code>" to the bot in a private WeChat chat.
# 不用手机 APP 添加主人：打印一个 10 分钟有效的验证码，要当主人的微信私聊机器人发「绑定 <验证码>」。
#   powershell -ExecutionPolicy Bypass -File scripts\bind-owner.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envText = [IO.File]::ReadAllText((Join-Path $root ".env"))
$token = [regex]::Match($envText, "(?m)^APP_TOKEN=[ \t]*(\S+)").Groups[1].Value
if (-not $token) { throw "APP_TOKEN is missing in .env: run scripts\setup.ps1 first" }
$r = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8810/api/owners/bind" -Headers @{ Authorization = "Bearer $token" }
Write-Host ""
Write-Host "  From the new owner's WeChat, send this to the bot in a private chat (valid 10 minutes):"
Write-Host "  用要当主人的微信，私聊机器人发送（10 分钟内有效）："
Write-Host ""
Write-Host "      绑定 $($r.code)" -ForegroundColor Yellow
Write-Host ""
