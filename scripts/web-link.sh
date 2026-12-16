#!/bin/sh
# Print the login link for the web app (iPhone, or any browser on your tailnet). Same as web-link.ps1.
# 打印网页版（iPhone 或任何连着 tailnet 的浏览器）的登录链接。
#   sh scripts/web-link.sh
# The part after # never reaches a server and the link only works inside your tailnet, but it is your
# password: send it only to your own phone. APP_SERVER=https://... overrides the address.
set -eu
cd "$(dirname "$0")/.."
[ -f .env ] || { echo ".env not found: run scripts/setup.sh first" >&2; exit 1; }
val() { sed -n "s/^$1=[[:space:]]*//p" .env | head -n 1 | sed 's/[[:space:]]*$//'; }
token="$(val APP_TOKEN)"
[ -n "$token" ] || { echo "APP_TOKEN is missing in .env: run scripts/setup.sh first" >&2; exit 1; }
ts_name="$(val TS_HOSTNAME)"; ts_name="${ts_name:-wechat-bot}"
server="${APP_SERVER:-}"
# The bot's own tailscale container knows its full name; otherwise use this machine's Tailscale.
if [ -z "$server" ] && command -v docker >/dev/null 2>&1; then
    dns="$(docker exec wechat-bot-tailscale tailscale status --json 2>/dev/null | sed -n 's/.*"DNSName"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
    [ -n "$dns" ] && server="https://${dns%.}"
fi
if [ -z "$server" ] && command -v tailscale >/dev/null 2>&1; then
    suffix="$(tailscale status --json 2>/dev/null | sed -n 's/.*"MagicDNSSuffix"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
    [ -n "$suffix" ] && server="https://$ts_name.$suffix"
fi
[ -n "$server" ] || { echo "can't find the bot's Tailscale address (is wechat-bot-tailscale running?): run APP_SERVER=https://<TS_HOSTNAME>.<Tailnet DNS name> sh scripts/web-link.sh" >&2; exit 1; }
printf '\n  Open this on your phone (Safari on iPhone), then Share -> Add to Home Screen:\n'
printf '  在手机上打开（iPhone 用 Safari），再点 分享 → 添加到主屏幕：\n\n      %s/#token=%s\n\n' "${server%/}" "$token"
printf '  The link contains your access code: send it only to yourself. 链接里有访问口令，只发给自己。\n'
