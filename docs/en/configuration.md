# Configuration

[中文](../zh-CN/configuration.md) · English

Settings live in two places:

- `.env`: the model, secrets, voice, anything fixed at start-up. After editing, run `docker compose up -d`; containers
  whose settings changed get recreated.
- The Settings page in the phone app or web app: who the bot answers, who the owners are, what everyone else may use.
  Changes apply right away. `BOT_PRIVATE_CHATS` and `BOT_GROUPS` in `.env` are only used on the very first start; after
  that the phone's settings win.

The app and the bot's own messages are in Chinese.

## Language model

| Variable | Notes |
| --- | --- |
| `LLM_API_FORMAT` | `openai` or `anthropic`, default `openai` |
| `LLM_BASE_URL` | Base URL from your provider's docs. For the openai format it usually ends in `/v1`; the bot adds `/chat/completions`. Can be left empty for the anthropic format |
| `LLM_API_KEY` | API key |
| `LLM_MODEL` | Model name |
| `LLM_PROXY` | HTTP proxy, if the API needs one. For a proxy on the Docker host, use `http://host.docker.internal:<port>` |

What the model needs:

- Tool calling (function calling). Reminders, memos and memory are all tools; without it the bot can only chat.
- Vision, to look at pictures. A text-only model is told "there's a picture here you can't see".
- Local models are fine as long as the server speaks the openai format (Ollama, vLLM and so on):
  `LLM_BASE_URL=http://host.docker.internal:<port>/v1`.

Web search:

- The anthropic format has search and page reading built in. They run on the provider's side and cost extra per use.
- With the openai format the bot reads pages itself, and search needs [SearXNG](https://docs.searxng.org/). Add
  `COMPOSE_PROFILES=search` and `SEARCH_URL=http://search:8080` to `.env`, and `docker compose up -d` starts a private
  SearXNG just for the bot. If you already run one, point `SEARCH_URL` at it (turn on its json format).
  The bot works without search too; it just tells people it can't look up the latest news.

Other model settings:

| Variable | Default | Notes |
| --- | --- | --- |
| `BOT_LLM` | empty | `mock` = no model calls, it always answers "（模拟回复）收到：…"; handy for testing sending and receiving |
| `BOT_EFFORT` | `medium` | anthropic format only: reasoning effort, `low` `medium` `high` `xhigh` `max`; higher is slower and costs more |
| `BOT_TOOL_EFFORT` | `medium` | Same, for reminders, memos and scheduled tasks |
| `BOT_WEB_TOOLS` | automatic | Same, `basic` or `dynamic` search tools. Small models default to `basic`, which is faster and cheaper |

## The bot

| Variable | Default | Notes |
| --- | --- | --- |
| `BOT_TZ` | `Asia/Shanghai` | Time zone, written as Region/City (`Asia/Shanghai`, `Europe/London`, `America/New_York`…). Reminders, "today" and "tomorrow" use it; daylight saving is handled |
| `BOT_NAME` | empty | The bot's name |
| `BOT_CURRENCY` | from the time zone | Currency for expenses when nobody says one, e.g. `USD`. Empty = guessed from `BOT_TZ` |
| `BOT_PERSONA_FILE` | `personas/default.txt` | Speaking-style file, relative to `brain/`. `BOT_PERSONA_FILE=` with nothing after it gives a plain assistant tone |
| `BOT_PERSONA` | empty | One more instruction added after the style |
| `BOT_OWNER_CHAT` | `文件传输助手` | The account's own chat (File Transfer). Messages sent there from the bot's phone count as the owner talking. Empty = off |
| `BOT_PRIVATE_CHATS` | empty | Private chats to answer at first, comma-separated, names as WeChat shows them; `*` = all |
| `BOT_GROUPS` | empty | Groups to answer at first; in groups it only answers when @-mentioned; `*` = all |
| `WX_WATCH_CHATS` | empty | Chats to read besides the ones on the reply lists (kept as context only, not answered), comma-separated. When a reply list is "all" (`*`), every chat is read. A chat that is read shows as read on the phone |
| `BOT_HISTORY` | `40` | How many recent messages go along with each reply |
| `BOT_DEBOUNCE` / `BOT_MEDIA_DEBOUNCE` | `2.0` / `8.0` | Seconds to wait when someone sends several messages in a row. A bit longer after a picture or file, since a question usually follows |

## Speaking style

The default style is `brain/personas/default.txt` (in Chinese): lively and playful, but caring when someone is upset or
in trouble, and careful with facts. The default voice tone goes with it.

For a different style, write a text file like `brain/personas/example.txt`, put it in `brain/personas/`, set
`BOT_PERSONA_FILE=personas/<file>` in `.env` and restart `wechat-bot-brain`.

## Identity and secrets

`scripts/setup` generates these; you normally leave them alone.

| Variable | Notes |
| --- | --- |
| `WX_HOSTNAME` / `WX_MAC` | Hostname and MAC address of the WeChat container. WeChat uses them to tell whether it's the same computer, so keep them when you move |
| `BRIDGE_TOKEN` | Token between the WeChat side and the brain |
| `APP_TOKEN` | Access code for the phone app and web app |
| `VNC_PASSWORD` | Password for WeChat's remote screen, at most 8 characters |

## Phone and remote access

| Variable | Default | Notes |
| --- | --- | --- |
| `TS_HOSTNAME` | `wechat-bot` | The bot's machine name in Tailscale; the phone connects to `https://<TS_HOSTNAME>.<Tailnet DNS name>` ([how to find it](installation.md#finding-your-tailscale-address)) |
| `TS_AUTHKEY` | empty | Auth key for the first Tailscale login. Without it, find the login link in `docker logs wechat-bot-tailscale` |
| `VNC_BIND` | `127.0.0.1` | Who can reach the remote screen (port 6080). `0.0.0.0` = anyone on your local network (password protected) |
| `APP_BIND` | `127.0.0.1` | Who can reach the phone API and web app (port 8810). `0.0.0.0` = anyone on your local network (access code required) |
| `APP_ID` | `com.wechatbot.app` | Android application id; change it to install two builds side by side |

## Ban risk

These lower the risk. Nothing removes it.

| Variable | Default | Notes |
| --- | --- | --- |
| `BOT_HUMANIZE` | `1` | Waits about as long as reading and typing would take (two seconds or so at least). `0` = answer at once |
| `BOT_QUIET_HOURS` | empty | No replies to others in this window, e.g. `00:30-07:30`; it catches up afterwards. Owner chats and reminders aren't affected |
| `BOT_MAX_PER_MIN` / `_HOUR` / `_DAY` | `8` / `80` / `400` | Sending limits for the whole account (replies plus reminders). Past the limit messages queue up; a reply that would be more than 5 minutes late is dropped |
| `WX_OPEN_DELAY` | `0.8-2.5` | Random pause in seconds before opening a chat with new messages |

## Memory and contacts

| Variable | Default | Notes |
| --- | --- | --- |
| `BOT_MEMORY_IDLE` | `600` | Seconds a chat has to be quiet before new messages are folded into long-term memory |
| `BOT_CONTACTS_SYNC_HOURS` | `12` | How often to re-read WeChat's contact list (for picking people on the phone). `0` = only when you tap sync |

## Voice replies (optional)

Voice turns on once the URL, key and voice are all set.

Take [breezeblue.ai](https://breezeblue.ai) as an example. Checking in each day gives you credits, which is about
enough for one person:

1. Sign up and create an API key in the developer console.
2. Pick a voice you like in the voice library and note its voice_id.
3. Fill in `.env` (`.env.example` already has the first two lines):

   ```ini
   TTS_FORMAT=text-to-speech
   TTS_API_URL=https://api.breeze.blue/v1
   TTS_API_KEY=your key
   TTS_VOICE=the voice_id
   ```

4. Run `docker compose up -d`.

| Variable | Default | Notes |
| --- | --- | --- |
| `TTS_FORMAT` | `speech` | API format, see below |
| `TTS_API_URL` | empty | Base URL, e.g. `https://.../v1` |
| `TTS_API_KEY` | empty | API key |
| `TTS_VOICE` | empty | Voice name or id from your provider |
| `TTS_MODEL` | empty | Model name, only if the provider wants one |
| `TTS_PROXY` | empty | HTTP proxy, if needed |
| `BOT_VOICE_INSTRUCTIONS` | a playful, light tone | How the voice should sound; services that don't support it ignore it |
| `BOT_VOICE_DAILY_CHARS` | `2000` | Characters a day it may speak; after that it answers in text |
| `BOT_VOICE_MIRROR` | `0` | `1` = answer voice messages with voice |

For another service, pick the format its docs describe:

- `speech`: `POST <url>/audio/speech`, header `Authorization: Bearer <key>`, body with `model`, `voice`, `input`.
- `text-to-speech`: `POST <url>/text-to-speech/<voice>`, header `xi-api-key: <key>`, body with `text`.

Both have to return mp3. It only answers with voice when someone asks for it ("发语音", "说给我听"). Don't clone
anyone's voice.

## Build only

| Variable | Notes |
| --- | --- |
| `PIP_INDEX_URL` | pip mirror for building the brain image |

## Reply rules

- Private chats: the owner always; others only if they're on the list (or the list is `*`).
- Groups: when someone @-mentions the bot and it's either the owner or a group on the list.
- The owner chat: messages sent to `BOT_OWNER_CHAT` (File Transfer) from the bot's own phone.

In groups the reply starts with "@name ", but that's plain text; WeChat doesn't send a real mention notification.
Several messages in a row get one reply, each chat gets at most 6 replies a minute, and the bot's own messages never
set it off. Every message in a chat the bot reads is kept as context, not only the ones it answers.

## Owners

- Recognized by WeChat ID (the "微信号" on the profile card), never by nickname or remark. You can have several.
- To add one: run `scripts/bind-owner.sh` (`scripts\bind-owner.ps1` on Windows) or use 设置 → 主人 → 添加主人 on the
  phone. You get a 6-digit code; the new owner sends `绑定 123456` to the bot in a private chat. The code works for
  10 minutes and is thrown away after 5 wrong tries.
- Owners can use everything, have no daily limit, and can see and change everyone's reminders.
- With several owners, pick one with 设为管理员 (make admin) under 设置 → 主人. System notices (for example, a reminder
  or scheduled task that couldn't be sent) go only to the admin; if you don't pick one, it's the first owner. Until
  the admin has written to the bot in a private chat, notices go to File Transfer (文件传输助手).

## What others may use

On the phone under 设置 → 其他人能用什么:

| Item | Default | Notes |
| --- | --- | --- |
| Replies per person per day | 10 | When they run out it says so once that day. 0 = unlimited |
| Web | on | Search and reading pages |
| Voice | on | Comes out of the daily voice budget |
| Reminders | off | When on, people can only manage their own |
| Memos | off | Also covers expenses and lists |
| Scheduled tasks | off | Every run is a model call |
