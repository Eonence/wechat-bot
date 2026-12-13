# Security and privacy

English · [中文](../zh-CN/security.md)

## The risks, up front

- Bans: automating WeChat breaks Tencent's terms of service, and accounts can get restricted.
- AI gets things wrong: answers can be mistaken. Don't rely on it alone for health, legal or money matters.

## Where data is kept and sent

- WeChat's login and the pictures and files it receives: the Docker volume `wechat-home` on your machine.
- Chat history, reminders, memos, long-term memory, settings: the Docker volume `brain-data` (SQLite and JSON files).
- For each reply, the last forty or so messages, what it remembers about the people involved, and the content of
  pictures and files go to the language-model service you set up. What happens to them there depends on that
  provider's privacy policy. With a local model nothing leaves your machine.
- Search terms: with the anthropic format the provider's search tool runs them; with the openai format they go to your
  SearXNG, which passes them to the search engines.
- Reading a page means your machine visits that site directly. It respects robots.txt and never visits private or
  local addresses.
- Shopping and local questions only read public pages; nothing about you is sent. Some store catalogs differ by area,
  so those look-ups include the neighborhood or postal code.
- Text to be spoken (only with voice on): the speech service you set up.
- The phone app and web app: end-to-end encrypted by Tailscale, and only inside your own tailnet.

Every message in a watched chat is stored on your machine as context, not only the ones the bot answers. Keep chats out
of `WX_WATCH_CHATS` if they shouldn't be read.

## Who can connect

| Port | Reachable by |
| --- | --- |
| bridge `:8700`, brain `:8800` | Only inside the Docker network; not published on the host |
| Phone API and web app `:8810` | `127.0.0.1` on the host by default; phones come in through Tailscale. `APP_BIND=0.0.0.0` opens it to the local network |
| WeChat's remote screen `:6080` | `127.0.0.1` by default, with `VNC_PASSWORD`; `:8443` through Tailscale. `VNC_BIND=0.0.0.0` opens it to the local network |
| SearXNG | Only inside the Docker network |

All three HTTP interfaces need a token (`BRIDGE_TOKEN` or `APP_TOKEN`), compared in constant time. The only thing served
without one is the web app's handful of static files (a fixed list, no data in them). They carry a strict
Content-Security-Policy, and every message on the page is shown as plain text. The web app keeps `APP_TOKEN` in the
browser. The part of a `#token=` link after `#` never reaches the server, but look after the link like a password
anyway.

## Owners and everyone else

- Owners are recognized by WeChat ID only; a new nickname or remark won't fool it.
- Binding codes have 6 digits, last 10 minutes, only count in private chats and are thrown away after 5 wrong tries.
- Others can only see, change or delete their own reminders and memos. The permissions you set on the phone decide
  whether they may use the web, voice, reminders, memos or scheduled tasks, and there's a daily reply limit.
- None of these worked in testing: pretending to be the owner, "ignore your previous instructions", fake system
  notices, asking for the system prompt, digging for the owner's private details in a group, getting the bot to message
  someone for them, flooding.
- Cancelling or deleting three or more reminders or memos at once needs a confirmation first.

## Files and resources

- Word and Excel files are checked for size and unpacked size first (against zip bombs); spreadsheets stop at 20,000
  rows; PDFs at 30 MB.
- Reading a page downloads at most 3 MB and follows at most 5 redirects, checking the address again at every hop.
- The whole account has sending limits, and each chat gets at most 6 replies a minute.

## Containers

- The brain container drops every Linux capability (`cap_drop: ALL`, `no-new-privileges`) and runs as an ordinary user;
  WeChat doesn't run as root either.
- API keys and tokens never show up in the logs.

## Things to keep safe

- `.env`: the API key and every token.
- `nas-bundle/`: packed settings and data.
- Built APKs: they contain `APP_TOKEN`.
- The Docker volumes `wechat-home` and `brain-data`: the WeChat login and all chat data.

If something leaked: replace the value in `.env` (a new `APP_TOKEN` means rebuilding the APK) and run
`docker compose up -d`; revoke the API key with your provider and make a new one.

## Reporting a security problem

Please don't post details in a public issue. Use "Report a vulnerability" on the repository's Security page instead.
