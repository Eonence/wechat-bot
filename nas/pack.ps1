# Ready-made images + code + config for a NAS that can't build images, or to move a running bot
# with its data, in nas-bundle\wechat-bot (upload that folder to the NAS).
# 给不能自己构建镜像的 NAS 用，或者连数据一起把机器人搬到另一台机器：打包到 nas-bundle\wechat-bot。
#
#   powershell -ExecutionPolicy Bypass -File nas\pack.ps1 -NasPath "/real/path/on/nas/wechat-bot"
#       images + code + config (a bot running on this PC keeps running)
#   powershell -ExecutionPolicy Bypass -File nas\pack.ps1 -NasPath "..." -Data
#       also STOPS the bot on this PC and exports its data (WeChat login, chat history, memory,
#       reminders, Tailscale identity) into migrate\. Do this right before starting it on the NAS:
#       the same WeChat account and the same Tailscale name must never run in two places at once.
#
# -NasPath: the uploaded folder's real path on the NAS. Without it, docker-compose.yml keeps
#           /BASE and you replace it in the NAS's Compose editor.
param([string]$NasPath = "", [switch]$Data)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root "nas-bundle\wechat-bot"
$utf8 = New-Object System.Text.UTF8Encoding $false
New-Item -ItemType Directory -Force $out, "$out\images", "$out\migrate" | Out-Null

# Settings from .env (run scripts\setup.ps1 first).
$envPath = Join-Path $root ".env"
if (-not (Test-Path $envPath)) { throw ".env not found: run scripts\setup.ps1 first" }
$envText = [IO.File]::ReadAllText($envPath, $utf8)
function Get-EnvValue([string]$name, [string]$default = "") {
    $m = [regex]::Match($envText, "(?m)^$name=[ \t]*(.*?)[ \t]*\r?$")
    if ($m.Success -and $m.Groups[1].Value) { return $m.Groups[1].Value } else { return $default }
}
foreach ($k in "WX_HOSTNAME", "WX_MAC", "BRIDGE_TOKEN", "VNC_PASSWORD") {
    if (-not (Get-EnvValue $k)) { throw "$k is missing in .env: run scripts\setup.ps1 first" }
}

# Code (mounted read-only on the NAS) and config.
foreach ($dir in "bot", "brain") {
    robocopy (Join-Path $root $dir) (Join-Path $out $dir) /MIR /XD __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "copying $dir failed" }
}
Copy-Item (Join-Path $PSScriptRoot "tailscale-serve.json") $out -Force

$compose = [IO.File]::ReadAllText((Join-Path $PSScriptRoot "docker-compose.yml"), $utf8)
$compose = $compose.Replace("__WX_HOSTNAME__", (Get-EnvValue "WX_HOSTNAME")).Replace("__WX_MAC__", (Get-EnvValue "WX_MAC"))
$compose = $compose.Replace("__BOT_TZ__", (Get-EnvValue "BOT_TZ" "Asia/Shanghai")).Replace("__TS_HOSTNAME__", (Get-EnvValue "TS_HOSTNAME" "wechat-bot"))
if ($NasPath) { $compose = $compose.Replace("/BASE", $NasPath.TrimEnd('/')) }
[IO.File]::WriteAllText((Join-Path $out "docker-compose.yml"), $compose, $utf8)

# Each container gets only what it needs: the WeChat side never sees the API keys.
function Select-Env([string[]]$names, [switch]$Except) {
    ($envText -split "`n" | Where-Object {
        $n = ($_ -split "=", 2)[0].Trim()
        if ($_ -match "^\s*#" -or $_ -notmatch "=") { return $Except }
        if ($Except) { $names -notcontains $n } else { $names -contains $n }
    }) -join "`n"
}
$wechatVars = "BRIDGE_TOKEN", "WX_WATCH_CHATS", "WX_OPEN_DELAY", "VNC_PASSWORD"
$notForBrain = "TS_AUTHKEY", "VNC_PASSWORD", "WX_HOSTNAME", "WX_MAC", "APP_ID", "PIP_INDEX_URL", "VNC_BIND", "APP_BIND", "COMPOSE_PROFILES"
[IO.File]::WriteAllText((Join-Path $out "bot.env"), (Select-Env $notForBrain -Except), $utf8)
[IO.File]::WriteAllText((Join-Path $out "wechat.env"), (Select-Env $wechatVars), $utf8)
[IO.File]::WriteAllText((Join-Path $out "tailscale.env"), (Select-Env "TS_AUTHKEY"), $utf8)

# Images (the NAS cannot build them): import these in the NAS's Docker app.
$images = [ordered]@{ "wechat-bot" = "wechat-bot:dev"; "wechat-bot-brain" = "wechat-bot-brain:dev"; "tailscale" = "tailscale/tailscale:latest" }
foreach ($name in $images.Keys) {
    Write-Host "saving image $($images[$name]) ..."
    docker save -o (Join-Path $out "images\$name.tar") $images[$name]
    if ($LASTEXITCODE -ne 0) { throw "docker save $($images[$name]) failed (build it first: docker compose build)" }
}

# Name of the volume mounted at a path in a container (first container name that exists).
function Get-VolumeName([string[]]$containers, [string]$dest) {
    foreach ($c in $containers) {
        $json = docker inspect $c --format "{{json .Mounts}}" 2>$null
        if ($LASTEXITCODE -ne 0) { continue }
        $name = ($json | ConvertFrom-Json | Where-Object { $_.Destination -eq $dest } | Select-Object -First 1).Name
        if ($name) { return $name }
    }
    throw "no volume at $dest in $($containers -join ' / ')"
}

if ($Data) {
    # (wechat-robot* = container names before the project was renamed)
    $vols = [ordered]@{
        "wechat-home"     = Get-VolumeName @("wechat-bot", "wechat-robot") "/home/wechat"
        "brain-data"      = Get-VolumeName @("wechat-bot-brain", "wechat-robot-brain") "/data"
        "tailscale-state" = Get-VolumeName @("wechat-bot-tailscale", "wechat-robot-tailscale") "/var/lib/tailscale"
    }
    Write-Host "stopping the bot on this PC ..."
    Push-Location $root
    docker compose stop
    Pop-Location
    foreach ($name in $vols.Keys) {
        Write-Host "exporting $name ($($vols[$name])) ..."
        docker run --rm --user 0 --entrypoint tar -v "$($vols[$name]):/v:ro" -v "$out\migrate:/out" `
            wechat-bot-brain:dev -cpf "/out/$name.tar" -C /v .
        if ($LASTEXITCODE -ne 0) { throw "exporting $name failed" }
    }
    Write-Host "The bot is now STOPPED on this PC. Start it on the NAS next."
    Write-Host "(To go back to the PC instead: stop it on the NAS first, then 'docker compose start' here.)"
} else {
    Write-Host "No data exported (add -Data when you are ready to move; that stops the bot here)."
}
Write-Host "Bundle: $out"
