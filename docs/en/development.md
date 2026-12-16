# Development

[中文](../zh-CN/development.md) · English

## How it works

The official Linux WeChat runs in Docker. Its interface is read through AT-SPI (the Linux accessibility interface) and
driven with xdotool and xclip (real mouse and keyboard input, clipboard paste). Nothing is injected or hooked, and no
WeChat file is modified.

```
 wechat container                                  brain container
 ┌───────────────────────────────┐   events     ┌──────────────────────────────────────┐
 │ WeChat ← AT-SPI / xdotool →   │ ──────────→  │ answer or not? history, memory, reminders │
 │ bot/bridge.py  (:8700)        │ ←──────────  │ → language model (web, vision, tools) │
 │   watch + send + fetch media  │   /send      │ brain/app.py (:8800)                  │
 └───────────────────────────────┘   /media     │ brain/appapi.py (:8810) ← phone app   │
                                                └──────────────────────────────────────┘
                                                     ↑ tailscale container (tailnet only)
```

## Layout

| Path | Role |
| --- | --- |
| `Dockerfile`, `docker/` | WeChat image: Ubuntu 24.04 + the official WeChat deb + Xvfb/openbox/x11vnc/noVNC + AT-SPI + a PulseAudio virtual sound card; `docker/start.sh` is the entry point |
| `bot/wxlinux.py` | Low level: read controls, click / type, clipboard, screen pixels, a cross-process UI lock |
| `bot/wxview.py` | UI structure: chat list, current chat, input box, message list, login state, opening a chat |
| `bot/send.py` | Send text, pictures, voice |
| `bot/receive.py` | Read messages (direction, type, group sender), fetch pictures / files / stickers, voice-to-text, watch for new messages |
| `bot/contacts.py` | Read all friends and saved groups from WeChat's contact list |
| `bot/bridge.py` | Service: pushes events to the brain; serves `/send`, `/media/<name>`, `/contacts`, `/health` |
| `bot/audio.py` | Virtual microphone tools |
| `brain/app.py` | Whether to answer, history, scheduling, due reminders, scheduled tasks |
| `brain/llm.py` | The model call: system prompt, anthropic-format requests and their web tools, rewriting pasted foreign-language sentences |
| `brain/openai_api.py` | openai-format requests (`/chat/completions`): message conversion, tool rounds, falling back to text when the model can't see pictures |
| `brain/web.py` | Web access for the openai format: SearXNG search and page reading (no private addresses, respects robots.txt) |
| `brain/tools.py` | Tools the model can call: reminders, tasks, memos, expenses, lists, memory, store catalogs, local sites (scoped to the speaker) |
| `brain/memory.py` | Long-term memory: distils new chat into per-person facts and chat summaries when idle |
| `brain/content.py` | Turns pictures, PDF, Word, Excel and text into content the model can read |
| `brain/settings.py` | Owners, binding codes, reply scope, permissions |
| `brain/appapi.py` | The phone app's JSON API; also serves the web app |
| `brain/web/` | The web app for iPhone / any browser (plain JS, no build step); `brain/web-custom/` overrides files |
| `brain/db.py`, `brain/store.py` | SQLite (reminders, memos, memory, settings) and per-chat history files |
| `brain/humanize.py` | Reply pacing, global rate limits, quiet hours |
| `brain/everyday.py` | Expenses, lists, calculator, dates and the lunar calendar, chat history |
| `brain/lunar.py` | Chinese lunar calendar (1901–2099): conversion both ways, festivals |
| `brain/shopping.py` | Shopping, price and everyday sites per country, store catalogs |
| `brain/voice.py`, `brain/contacts.py` | Speech synthesis (two API formats), contact cache |
| `brain/VERSION`, `brain/version.py` | The version, shared by the bot, the web app and the Android app |
| `android/` | Android app (Kotlin + Jetpack Compose), built in Docker |
| `nas/` | Template and pack scripts for a NAS that can't build images, and for moving house |
| `scripts/` | `setup` (creates `.env`), `bind-owner` (add an owner without the app), `web-link` (login link for the web app) |
| `tests/` | Offline tests and everyday scenarios |

## How messages are received

AT-SPI gives the text of a message but not who sent it, so:

1. Finding new messages: it watches every row of the chat list (preview and unread count) and reads the chat whose row
   changed. The open chat's message list is watched directly as well.
2. Who said it: screen pixels show which side the avatar is on. Left is someone else, right is the account itself, and
   neither means a time stamp or system notice.
3. Who said it in a group: it single-clicks the avatar, reads the profile card that pops up (name and WeChat ID only)
   and presses Esc. Results are cached by avatar pixels, so each person is clicked once. Never double-click an avatar:
   that sends a "pat".
4. Catching up: the message list only holds the rows on screen, so after a burst it pages up. Wheel notches need at
   least 200 ms between them, or they get accelerated.
5. Pictures, files and voice: right-click the message. For a picture "复制" (copy) puts the original image on the
   clipboard; for a file it puts the local path there; for voice there's "语音转文字" (to text). Stickers can't be
   copied, so they're cut out of the screen.

Opening a chat to read it also marks it read on the phone.

## UI structure (WeChat 4.1.13.29)

| Element | Role / name | Notes |
| --- | --- | --- |
| Chat list | `list '会话'` → `list item` | Name lines: chat name, unread `[2条]`, marker `[有人@我]`, preview, time |
| Current chat title | `label` above the chat | Groups carry a member count, e.g. `家人群(3)` |
| Input box | `text`, named after the chat | Has the Text interface (draft readable) |
| Send / voice | `push button '发送'`, `'发语音'` | "发送" disabled while the box is empty |
| Message list | `list '消息'` → `list item` | No sender / direction; visible rows only |
| Message names | text as is; `图片`; `语音3"秒…`; `文件\n<name>\n44.4K`; `动画表情`; time `14:50` | The sender name above group bubbles is not exposed |
| Profile card | top-level `filler` after clicking an avatar | the value follows `label '微信号：'` |
| Contacts | `list '通讯录'` → section headers (`联系人5`), letters, contacts | visible rows only; scroll to page |
| Login | `push button '二维码'` or `push button '登录'` | "登录" then needs confirmation on the phone |

Debugging:

```powershell
docker exec wechat-bot python3 /opt/bot/atspi_dump.py --visible --depth 25     # control tree
docker exec wechat-bot python3 /opt/bot/receive.py sessions                     # chat list
docker exec wechat-bot python3 /opt/bot/receive.py read --chat 文件传输助手       # read one chat
docker exec wechat-bot python3 /opt/bot/send.py --chat 文件传输助手 --text "test"  # dry run; add --confirm to send
docker exec wechat-bot python3 /opt/bot/contacts.py                             # read contacts
docker exec wechat-bot python3 /opt/bot/audio.py test                           # test the virtual microphone
```

## Notes

- One desktop login per WeChat account: logging in here signs it out on other computers.
- WeChat version: the build downloads Tencent's latest Linux package; `WECHAT_DEB_SHA256` in `docker-compose.yml` pins it,
  so a new release fails the build (its UI may have changed and need adapting).
- openbox must have no mouse bindings (`<mouse>` in `docker/openbox-rc.xml` stays empty) or WeChat receives no clicks.
- `xdotool mousemove --sync` hangs if the pointer is already there, so `--sync` isn't used.

## Tests

Offline tests cost nothing: no model calls, no WeChat, a throwaway database. They cover repeat rules and daylight
saving, permission isolation, owner binding and guessing protection, app API auth and bad requests, path traversal,
when messages get answered, daily limits, the error notice, zip bombs, both API formats' message conversion, blocking
private addresses when reading pages, speech request formats, and whether every endpoint the app calls exists:

```powershell
powershell -ExecutionPolicy Bypass -File tests\run-offline.ps1       # Linux/macOS: sh tests/run-offline.sh
```

Everyday scenarios use a real model and a fake WeChat, so they cost a little: 80-odd scenarios, including a set of
"bad actor" tests (impersonating the owner, prompt injection, prying, flooding). They use the model configured in
`.env`. Weather questions are about Shanghai unless `SIM_CITY` and `SIM_CITY_EN` say otherwise:

```powershell
powershell -ExecutionPolicy Bypass -File tests\run-sim.ps1            # Linux/macOS: sh tests/run-sim.sh
```

After changing `brain/`, run both if you can.

## Versions

The whole project has one version, in `brain/VERSION` (e.g. `1.0.0`). The brain prints it in its log at start-up and returns it from `/api/status`; `android/build.*` read it for the app's version (versionCode 1.2.3 → 10203, so it only goes up). It sits in `brain/` because a NAS update only swaps the brain folder, and the version should travel with it.

To release:

1. Change `brain/VERSION`: the third number for fixes, the second for new features, the first when old settings stop working as they are.
2. Say what changed at the top of `CHANGELOG.md` (Chinese) and `CHANGELOG.en.md` (English).
3. Commit, then tag: `git tag v1.0.1` and `git push --tags`.
4. Build the APK people download: `powershell -ExecutionPolicy Bypass -File android\build.ps1 -Public` (Linux / macOS:
   `sh android/build.sh --public`), create a GitHub Release for the tag and attach `wechat-bot-<version>.apk`.
   The first run creates a signing key in `android/signing/`. Back it up: every later version must be signed with it,
   or it won't install over the previous one.

Without `-Public`, the APK has the server address and `APP_TOKEN` from `.env` built in, so it connects right after
installing; that one is for your own phone only.

## Contributing

Issues and pull requests are welcome. Please run the offline tests first. Never commit `.env`, `nas-bundle/`, APKs,
`android/custom/` or `brain/web-custom/` (they're git-ignored). If you add a setting, update `.env.example` and both
`docs/*/configuration.md`.
