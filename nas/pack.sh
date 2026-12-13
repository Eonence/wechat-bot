#!/bin/sh
# Ready-made images + code + config in nas-bundle/wechat-bot (Linux / macOS). Same as nas/pack.ps1.
# 打包现成的镜像、代码和设置（Linux / macOS 版，和 nas/pack.ps1 一样）。
#
#   sh nas/pack.sh /real/path/on/nas/wechat-bot          images + code + config
#   sh nas/pack.sh /real/path/on/nas/wechat-bot --data   also STOPS the bot here and exports its data
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
out="$root/nas-bundle/wechat-bot"
nas_path="${1:-}"
data="${2:-}"
[ -f "$root/.env" ] || { echo ".env not found: run scripts/setup.sh first" >&2; exit 1; }
val() { sed -n "s/^$1=[[:space:]]*//p" "$root/.env" | head -n 1 | sed 's/[[:space:]]*$//'; }
for k in WX_HOSTNAME WX_MAC BRIDGE_TOKEN VNC_PASSWORD; do
    [ -n "$(val $k)" ] || { echo "$k is missing in .env: run scripts/setup.sh first" >&2; exit 1; }
done
mkdir -p "$out/images" "$out/migrate"

# Code (mounted read-only on the NAS) and config.
for d in bot brain; do
    rm -rf "${out:?}/$d"
    cp -R "$root/$d" "$out/$d"
    find "$out/$d" -name __pycache__ -type d -prune -exec rm -rf {} +
done
cp "$here/tailscale-serve.json" "$out/"

tz="$(val BOT_TZ)"; ts="$(val TS_HOSTNAME)"
sed -e "s|__WX_HOSTNAME__|$(val WX_HOSTNAME)|g" -e "s|__WX_MAC__|$(val WX_MAC)|g" \
    -e "s|__BOT_TZ__|${tz:-Asia/Shanghai}|g" -e "s|__TS_HOSTNAME__|${ts:-wechat-bot}|g" \
    "$here/docker-compose.yml" > "$out/docker-compose.yml"
if [ -n "$nas_path" ]; then
    nas_path="${nas_path%/}"
    sed -i.bak "s|/BASE|$nas_path|g" "$out/docker-compose.yml" && rm -f "$out/docker-compose.yml.bak"
fi

# Each container gets only what it needs: the WeChat side never sees the API keys.
grep -Ev '^(TS_AUTHKEY|VNC_PASSWORD|WX_HOSTNAME|WX_MAC|APP_ID|PIP_INDEX_URL|VNC_BIND|APP_BIND|COMPOSE_PROFILES)=' "$root/.env" > "$out/bot.env"
grep -E '^(BRIDGE_TOKEN|WX_WATCH_CHATS|WX_OPEN_DELAY|VNC_PASSWORD)=' "$root/.env" > "$out/wechat.env"
grep -E '^TS_AUTHKEY=' "$root/.env" > "$out/tailscale.env" || : > "$out/tailscale.env"
chmod 600 "$out"/*.env

# Images (the NAS cannot build them): import these in the NAS's Docker app.
for pair in wechat-bot=wechat-bot:dev wechat-bot-brain=wechat-bot-brain:dev tailscale=tailscale/tailscale:latest; do
    echo "saving image ${pair#*=} ..."
    docker save -o "$out/images/${pair%%=*}.tar" "${pair#*=}"
done

volume_at() {  # container path -> volume name
    docker inspect "$1" --format '{{range .Mounts}}{{if eq .Destination "'"$2"'"}}{{.Name}}{{end}}{{end}}' 2>/dev/null
}
if [ "$data" = "--data" ]; then
    wh="$(volume_at wechat-bot /home/wechat)"; bd="$(volume_at wechat-bot-brain /data)"
    tsv="$(volume_at wechat-bot-tailscale /var/lib/tailscale)"
    [ -n "$wh" ] && [ -n "$bd" ] && [ -n "$tsv" ] || { echo "containers not found: start them once with docker compose" >&2; exit 1; }
    echo "stopping the bot on this machine ..."
    (cd "$root" && docker compose stop)
    for pair in "wechat-home=$wh" "brain-data=$bd" "tailscale-state=$tsv"; do
        echo "exporting ${pair%%=*} ..."
        docker run --rm --user 0 --entrypoint tar -v "${pair#*=}:/v:ro" -v "$out/migrate:/out" \
            wechat-bot-brain:dev -cpf "/out/${pair%%=*}.tar" -C /v .
    done
    echo "The bot is now STOPPED here. Start it on the NAS next."
    echo "(To go back: stop it on the NAS first, then 'docker compose start' here.)"
else
    echo "No data exported (add --data when you are ready to move; that stops the bot here)."
fi
echo "Bundle: $out"
