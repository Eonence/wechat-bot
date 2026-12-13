#!/bin/sh
# One-time setup (Linux / macOS / NAS shell): create .env from .env.example and fill in random
# secrets and a device identity. Safe to run again: values that are already set are never changed.
#   sh scripts/setup.sh
# 一次性设置：从 .env.example 生成 .env，并填好随机口令和设备身份；再次运行不会改动已有的值。
set -eu
cd "$(dirname "$0")/.."
[ -f .env ] || { cp .env.example .env; echo "created .env from .env.example"; }

rand() { LC_ALL=C tr -dc 'abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789' </dev/urandom | head -c "$1"; }
hex() { LC_ALL=C tr -dc 'a-f0-9' </dev/urandom | head -c "$1"; }

filled=""
set_if_empty() {  # KEY VALUE
    if grep -Eq "^$1=[[:space:]]*[^[:space:]]" .env; then return; fi
    if grep -Eq "^$1=" .env; then
        awk -v k="$1" -v v="$2" 'BEGIN{FS=OFS="="} $1==k && NF==2 && $2 ~ /^[ \t]*$/ {print k "=" v; next} {print}' \
            .env > .env.tmp && mv .env.tmp .env
    else
        printf '\n%s=%s\n' "$1" "$2" >> .env
    fi
    filled="$filled $1"
}
set_if_empty BRIDGE_TOKEN "$(rand 40)"
set_if_empty APP_TOKEN "$(rand 40)"
set_if_empty VNC_PASSWORD "$(rand 8)"
set_if_empty WX_HOSTNAME "$(hex 12)"
# Locally administered, unicast MAC (02:...), never a real vendor's address.
set_if_empty WX_MAC "02:$(hex 10 | sed 's/../&:/g; s/:$//')"
chmod 600 .env 2>/dev/null || true

if [ -n "$filled" ]; then echo "generated:$filled"; else echo "nothing to generate; .env already complete"; fi
grep -Eq '^LLM_API_KEY=[[:space:]]*[^[:space:]]' .env || \
    echo "next: fill in LLM_BASE_URL, LLM_API_KEY and LLM_MODEL in .env (下一步：在 .env 里填大模型的接口地址、API key 和模型名), then: docker compose up -d --build"
