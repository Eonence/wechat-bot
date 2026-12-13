# One-time setup (Windows): create .env from .env.example and fill in random secrets and a
# device identity. Safe to run again: values that are already set are never changed.
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# 一次性设置：从 .env.example 生成 .env，并填好随机口令和设备身份；再次运行不会改动已有的值。
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $root ".env"
$utf8 = New-Object System.Text.UTF8Encoding $false
if (-not (Test-Path $envPath)) {
    Copy-Item (Join-Path $root ".env.example") $envPath
    Write-Host "created .env from .env.example"
}
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
function Get-Bytes([int]$n) { $b = New-Object byte[] $n; $rng.GetBytes($b); return $b }
function New-Secret([int]$n) {
    $chars = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    -join ((Get-Bytes $n) | ForEach-Object { $chars[$_ % $chars.Length] })
}
function New-Hex([int]$bytes) { -join ((Get-Bytes $bytes) | ForEach-Object { $_.ToString("x2") }) }

$values = [ordered]@{
    BRIDGE_TOKEN = New-Secret 40
    APP_TOKEN    = New-Secret 40
    VNC_PASSWORD = New-Secret 8                       # VNC uses at most 8 characters
    WX_HOSTNAME  = New-Hex 6                          # like a Docker container id
    # Locally administered, unicast MAC (02:...), never a real vendor's address.
    WX_MAC       = "02:" + ((Get-Bytes 5 | ForEach-Object { $_.ToString("x2") }) -join ":")
}
$text = [IO.File]::ReadAllText($envPath, $utf8)
$filled = @()
foreach ($k in $values.Keys) {
    if ($text -match "(?m)^$k=[ \t]*\S") { continue }          # already set: keep it
    if ($text -match "(?m)^$k=[ \t]*$") {
        $text = [regex]::Replace($text, "(?m)^$k=[ \t]*$", "$k=$($values[$k])")
    } else {
        $text = $text.TrimEnd() + "`n$k=$($values[$k])`n"
    }
    $filled += $k
}
[IO.File]::WriteAllText($envPath, $text, $utf8)
if ($filled) { Write-Host "generated: $($filled -join ', ')" } else { Write-Host "nothing to generate; .env already complete" }
if ($text -notmatch "(?m)^LLM_API_KEY=[ \t]*\S") {
    Write-Host "next: fill in LLM_BASE_URL, LLM_API_KEY and LLM_MODEL in .env (下一步：在 .env 里填大模型的接口地址、API key 和模型名), then: docker compose up -d --build"
}
