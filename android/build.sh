#!/bin/sh
# Build the phone app (Linux / macOS) with the connection baked in. Same as android/build.ps1.
# 编译手机 APP（Linux / macOS），并把服务器地址和访问口令写进去。
#   sh android/build.sh            Output: wechat-bot.apk
# APP_SERVER=https://... overrides the server (default https://<TS_HOSTNAME>.<tailnet>.ts.net).
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
[ -f "$root/.env" ] || { echo ".env not found: run scripts/setup.sh first" >&2; exit 1; }
val() { sed -n "s/^$1=[[:space:]]*//p" "$root/.env" | head -n 1 | sed 's/[[:space:]]*$//'; }
token="$(val APP_TOKEN)"
[ -n "$token" ] || { echo "APP_TOKEN is missing in .env: run scripts/setup.sh first" >&2; exit 1; }
app_id="$(val APP_ID)"; app_id="${app_id:-com.wechatbot.app}"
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
echo "server: ${server:-(none; enter it in the app)}"
echo "app id: $app_id"
version="$(head -n 1 "$root/brain/VERSION" | tr -d '[:space:]')"
echo "version: $version"

docker image inspect wechat-bot-android-builder >/dev/null 2>&1 || \
    docker build -f "$here/builder.Dockerfile" -t wechat-bot-android-builder "$here"
# android-debug-key keeps the signing key between builds (updates install over the old app).
docker run --rm -v "$here:/src" -v android-gradle-cache:/root/.gradle -v android-debug-key:/root/.android \
    wechat-bot-android-builder gradle --no-daemon --console=plain --quiet assembleRelease \
    "-PappServer=$server" "-PappToken=$token" "-PappId=$app_id" "-PappVersion=$version"
cp "$here/app/build/outputs/apk/release/app-release.apk" "$root/wechat-bot.apk"
echo "APK: $root/wechat-bot.apk"
