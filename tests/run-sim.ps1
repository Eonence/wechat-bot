# Everyday scenarios (tests/sim.py) against the real model API, with WeChat faked: a throwaway
# container, a fresh database in tests\out\data, nothing is sent to WeChat, voice synthesis is faked.
# Costs a little API money (about 100 model calls and 25 web searches).
# 日常场景测试：真的大模型、假的微信，临时数据库，不会发任何消息；会花一点 API 费用。
#   powershell -ExecutionPolicy Bypass -File tests\run-sim.ps1            # all
#   powershell -ExecutionPolicy Bypass -File tests\run-sim.ps1 16,18      # only these
#   $env:SIM_CITY="广州"; $env:SIM_CITY_EN="Guangzhou"                    # weather questions are about this city
param([string]$Only = "")
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $PSScriptRoot "out"
$envText = [IO.File]::ReadAllText((Join-Path $root ".env"))
$tz = [regex]::Match($envText, "(?m)^BOT_TZ=[ \t]*(\S+)").Groups[1].Value
if (-not $tz) { $tz = "Asia/Shanghai" }
Remove-Item -Recurse -Force (Join-Path $out "data") -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force (Join-Path $out "data") | Out-Null
Copy-Item (Join-Path $PSScriptRoot "sim.py") $out -Force
docker run --rm --name wechat-bot-sim --env-file (Join-Path $root ".env") -e TZ=$tz `
    -e "SIM_CITY=$env:SIM_CITY" -e "SIM_CITY_EN=$env:SIM_CITY_EN" `
    -e BRAIN_DATA=/sim/data -e BOT_HUMANIZE=0 -v "$(Join-Path $root 'brain'):/app:ro" -v "${out}:/sim" -w /app `
    wechat-bot-brain:dev python /sim/sim.py $Only 2>&1 | Where-Object { $_ -notmatch '^\d\d:\d\d:\d\d \[brain\]' }
Write-Host "Details: $out\results.json"
