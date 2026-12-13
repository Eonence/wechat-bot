# Offline tests (tests/test_offline.py): no model API calls, no WeChat, a throwaway database.
# 离线测试：不调用大模型、不碰微信，用临时数据库。
#   powershell -ExecutionPolicy Bypass -File tests\run-offline.ps1
#   powershell -ExecutionPolicy Bypass -File tests\run-offline.ps1 test_triggers,test_api_auth
param([string]$Only = "")
$root = Split-Path -Parent $PSScriptRoot
docker run --rm -e BOT_LLM=mock -e BRAIN_DATA=/tmp/brain -e APP_TOKEN=test-app-token -e BRIDGE_TOKEN=test-bridge `
    -e TZ=America/New_York -e BOT_HUMANIZE=0 -e TTS_API_KEY= -e BOT_PRIVATE_CHATS= -e BOT_GROUPS= `
    -v "$(Join-Path $root 'brain'):/app:ro" -v "$(Join-Path $root 'tests'):/tests:ro" `
    -v "$(Join-Path $root 'android'):/src/android:ro" -w /app wechat-bot-brain:dev python /tests/test_offline.py $Only
exit $LASTEXITCODE
