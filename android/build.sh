#!/bin/sh
# Build the phone app (Linux / macOS) with the connection baked in. Same as android/build.ps1.
# 编译手机 APP（Linux / macOS），并把服务器地址和访问口令写进去。
#   sh android/build.sh            Output: wechat-bot.apk
#   sh android/build.sh --public   The ready-made APK for a GitHub release (see build.ps1 -Public):
#                                  no server, token or android/custom inside, signed with the key in
#                                  android/signing (made on first use; back it up). Output: wechat-bot-<version>.apk
#                                  给 GitHub Release 用的通用安装包；android/signing 里的密钥要备份好。
# APP_SERVER=https://... overrides the server (default https://<TS_HOSTNAME>.<Tailnet DNS name>).
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
public=false
[ "${1:-}" = "--public" ] && public=true
version="$(head -n 1 "$root/brain/VERSION" | tr -d '[:space:]')"
if [ "$public" = true ]; then
    server=""; token=""; app_id="com.wechatbot.app"
    echo "public build: no server, no token / 通用版：不含地址和口令"
else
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
fi
echo "app id: $app_id"
echo "version: $version"

docker image inspect wechat-bot-android-builder >/dev/null 2>&1 || \
    docker build -f "$here/builder.Dockerfile" -t wechat-bot-android-builder "$here"
if [ "$public" = true ] && [ ! -f "$here/signing/release.properties" ]; then
    mkdir -p "$here/signing"
    pw="$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9')"
    docker run --rm -v "$here:/src" wechat-bot-android-builder keytool -genkeypair -noprompt \
        -keystore /src/signing/release.jks -storetype PKCS12 -alias wechat-bot -keyalg RSA -keysize 4096 \
        -validity 36500 -dname "CN=WeChat Bot" -storepass "$pw" -keypass "$pw"
    printf 'storeFile=release.jks\nalias=wechat-bot\npassword=%s\n' "$pw" > "$here/signing/release.properties"
    echo "New signing key in $here/signing - back it up / 新生成了签名密钥，请备份这个文件夹"
fi
# android-debug-key keeps the signing key between builds (updates install over the old app).
docker run --rm -v "$here:/src" -v android-gradle-cache:/root/.gradle -v android-debug-key:/root/.android \
    wechat-bot-android-builder gradle --no-daemon --console=plain --quiet assembleRelease \
    "-PappServer=$server" "-PappToken=$token" "-PappId=$app_id" "-PappVersion=$version" "-PpublicBuild=$public"
apk="$root/wechat-bot.apk"
[ "$public" = true ] && apk="$root/wechat-bot-$version.apk"
cp "$here/app/build/outputs/apk/release/app-release.apk" "$apk"
echo "APK: $apk"
