#!/bin/sh
# Make someone an owner without the phone app: prints a one-time code (valid 10 minutes);
# the new owner sends "绑定 <code>" to the bot in a private WeChat chat.
# 不用手机 APP 添加主人：打印一个 10 分钟有效的验证码，要当主人的微信私聊机器人发「绑定 <验证码>」。
#   sh scripts/bind-owner.sh
set -eu
cd "$(dirname "$0")/.."
token="$(sed -n 's/^APP_TOKEN=[[:space:]]*//p' .env | head -n 1 | tr -d '[:space:]')"
[ -n "$token" ] || { echo "APP_TOKEN is missing in .env: run scripts/setup.sh first" >&2; exit 1; }
code="$(curl -fsS -X POST -H "Authorization: Bearer $token" http://127.0.0.1:8810/api/owners/bind \
        | sed -n 's/.*"code"[[:space:]]*:[[:space:]]*"\([0-9]*\)".*/\1/p')"
[ -n "$code" ] || { echo "could not get a code: is the bot running (docker compose ps)?" >&2; exit 1; }
printf '\n  From the new owner'"'"'s WeChat, send this to the bot in a private chat (valid 10 minutes):\n'
printf '  用要当主人的微信，私聊机器人发送（10 分钟内有效）：\n\n      绑定 %s\n\n' "$code"
