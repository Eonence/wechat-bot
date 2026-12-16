# Troubleshooting

[中文](../zh-CN/troubleshooting.md) · English

The logs usually tell you what's wrong:

```sh
docker compose ps
docker logs --tail 50 wechat-bot-brain
docker exec wechat-bot tail -n 50 /home/wechat/logs/bridge.log
```

## Starting

**`docker compose up` says "run scripts/setup first"**
The device identity and tokens don't exist yet. Run `scripts/setup.sh` (`scripts\setup.ps1` on Windows).

**The build fails on WECHAT_DEB_SHA256**
Tencent released a new Linux WeChat. Its interface may have changed and needs adapting; check the issues to see
whether someone has already done it.

**Downloads during the build are slow or fail**
Configure a Docker registry mirror if Docker Hub is slow where you are, and set `PIP_INDEX_URL` in `.env` to a pip mirror.

**ARM machine (Raspberry Pi, Apple-silicon Mac, ARM NAS)**
Not for now: it has only been tested on x86_64, and the image installs the x86_64 build of WeChat.

## WeChat

**The remote screen won't open**
<http://localhost:6080/vnc.html> only works on the machine running Docker. From other devices use Tailscale,
`https://<TS_HOSTNAME>.<Tailnet DNS name>:8443/vnc.html` ([how to find it](installation.md#finding-your-tailscale-address)), or set `VNC_BIND=0.0.0.0`
in `.env` and open `http://<machine-ip>:6080/vnc.html`.

**I clicked 登录 (Log in), but the phone never gets the request**
Click 取消 (Cancel) on the remote screen. It switches to a QR code; scan it with the bot's phone (WeChat → ＋ → 扫一扫).

**Every restart needs a tap on the phone**
That's how the WeChat client works; it isn't about the device identity. Restart the `wechat-bot` container as little as you can.

**Suddenly a new QR scan, as if it were a new computer**
`WX_HOSTNAME` or `WX_MAC` changed, or the `wechat-home` volume was deleted. Take both values and the volume's data along when you move.

**WeChat restricted the account**
All you can do is lower the risk: a spare account, fewer messages, `BOT_QUIET_HOURS`, lower `BOT_MAX_PER_*`, and not
letting it talk in lots of groups.

## Replies

**It receives messages but doesn't answer**
- Find the message in the brain log. No `| reply` at the end means it's outside the reply rules (private chat list,
  group list, or no @ in a group).
- `daily limit`: that person has used up today's replies.
- `model error`: the reason follows. Usually a wrong API key, no credit left, a wrong model name or base URL, or no
  network (set `LLM_PROXY` if you need a proxy).

**It doesn't see messages at all**
- The chat is neither on the reply lists in the phone app nor in `WX_WATCH_CHATS`. Unless a reply list is "all", the bot doesn't read chats that aren't on it.
- The bridge log doesn't show state `main`: WeChat isn't logged in, or it's locked.

**It says a reminder is set, but it isn't**
The model probably doesn't support tool calling. Use one that does.

**It can't see pictures**
The model has no vision. Use one that does.

**It says it can't look up current news**
The openai format needs search: add `COMPOSE_PROFILES=search` and `SEARCH_URL=http://search:8080` to `.env` and run `docker compose up -d`.

**Replies are slow**
There's a deliberate typing pause (`BOT_HUMANIZE=1`), and web searches take a few seconds. For speed: `BOT_HUMANIZE=0`, or a faster model.

**It replies "这会儿有点卡" (having trouble right now)**
The model API failed (overloaded, network, credit). It says so once per chat per 10 minutes; the brain log has the details.

## Phone

**"Can't connect"**
- Is Tailscale on, on the phone? Is the `wechat-bot-tailscale` container running?
- Without `TS_AUTHKEY`, check `docker logs wechat-bot-tailscale` for a login link that needs approving.
- Is the address in the app right? Check it under 设置 → 手动修改连接; it must start with `https://`.

**A new APK won't install (signature conflict)**
The app on the phone was signed differently (for example, you built it yourself). Uninstall it first, install the
new one, then enter the address and code again.

**"Wrong access code"**
`APP_TOKEN` in `.env` changed. Enter the new code in the APK under 设置 → 手动修改连接; log in to the web app again
with the new link.

## Voice

**No voice messages**
`TTS_API_URL`, `TTS_API_KEY` and `TTS_VOICE` must all be set. For people who aren't owners, check that the voice
permission is still on. Past the daily budget it sends text. The brain log says why speech failed.
`docker exec wechat-bot python3 /opt/bot/audio.py test` tests the virtual microphone.

## Data

**Backups**: the Docker volumes `wechat-home`, `brain-data` and `tailscale-state`, plus `.env`. For a `nas/` bundle
deployment, the `data/` folder and the three `.env` files.

**Starting over**: `docker compose down -v` deletes everything, the WeChat login included. Think twice.
