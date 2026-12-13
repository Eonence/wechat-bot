#!/bin/sh
# Offline tests (Linux / macOS): no model API calls, no WeChat, a throwaway database.
#   sh tests/run-offline.sh [test_name,test_name]
root="$(cd "$(dirname "$0")/.." && pwd)"
exec docker run --rm -e BOT_LLM=mock -e BRAIN_DATA=/tmp/brain -e APP_TOKEN=test-app-token -e BRIDGE_TOKEN=test-bridge \
    -e TZ=America/New_York -e BOT_HUMANIZE=0 -e TTS_API_KEY= -e BOT_PRIVATE_CHATS= -e BOT_GROUPS= \
    -v "$root/brain:/app:ro" -v "$root/tests:/tests:ro" -v "$root/android:/src/android:ro" -w /app \
    wechat-bot-brain:dev python /tests/test_offline.py "$@"
