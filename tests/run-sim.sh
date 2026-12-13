#!/bin/sh
# Everyday scenarios (tests/sim.py) against the real model API, with WeChat faked: a throwaway
# container, a fresh database in tests/out/data, nothing is sent to WeChat, voice synthesis is faked.
# Costs a little API money (about 100 model calls and 25 web searches).
# 日常场景测试：真的大模型、假的微信，临时数据库，不会发任何消息；会花一点 API 费用。
#   sh tests/run-sim.sh            # all
#   sh tests/run-sim.sh 16,18      # only these
#   SIM_CITY=广州 SIM_CITY_EN=Guangzhou sh tests/run-sim.sh    # weather questions are about this city
set -e
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
out="$here/out"
tz="$(sed -n 's/^BOT_TZ=[[:space:]]*\([^[:space:]]*\).*/\1/p' "$root/.env" | head -n 1)"
[ -n "$tz" ] || tz="Asia/Shanghai"
rm -rf "$out/data"
mkdir -p "$out/data"
cp "$here/sim.py" "$out/"
docker run --rm --name wechat-bot-sim --env-file "$root/.env" -e "TZ=$tz" \
    -e "SIM_CITY=${SIM_CITY:-}" -e "SIM_CITY_EN=${SIM_CITY_EN:-}" \
    -e BRAIN_DATA=/sim/data -e BOT_HUMANIZE=0 -v "$root/brain:/app:ro" -v "$out:/sim" -w /app \
    wechat-bot-brain:dev python /sim/sim.py "${1:-}" 2>&1 | grep -v '^[0-9][0-9]:[0-9][0-9]:[0-9][0-9] \[brain\]' || true
echo "Details: $out/results.json"
