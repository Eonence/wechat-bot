# WeChat Bot

[中文](README.md) · English

Turns a WeChat account into an AI assistant. The official Linux WeChat client runs in Docker, and incoming messages go
to whichever language model you set up.

What it does:

- Chats and answers questions, and looks up things that change (weather, news, exchange rates, places nearby) on
  the web, with the link it used
- Reads pictures, PDFs, Word and Excel files
- Sets reminders and scheduled tasks, like sending you the weather every morning
- Keeps memos and expenses, and shopping lists a whole family can share in a group
- Sums up group chats and remembers things about people
- Answers with a voice message when you ask for one

From your phone you can manage reminders, memos, chat history and permissions: [download the Android app](https://github.com/Eonence/wechat-bot/releases/latest),
or use the web app on Android or iPhone.

A word of warning first: automating WeChat breaks Tencent's terms of service, and accounts can get restricted.

## Allowed use

- Personal study and personal use only.
- No commercial use.
- No marketing, no running accounts in bulk (群控), no harassment.
- If an account gets restricted or banned, or there's legal trouble, that's on the person running it.

## How it works

```
 wechat container                               brain container
 ┌──────────────────────────────┐  new messages ┌───────────────────────────────┐
 │ official Linux WeChat         │ ───────────→  │ reply or not, history, memory │
 │ reads the UI via AT-SPI       │ ←───────────  │ asks the language model       │
 │ types and clicks via xdotool  │  what to send │                               │
 └──────────────────────────────┘               └───────────────────────────────┘
                                                    ↑ your phone, over Tailscale
```

No code injection and no changes to WeChat's files. It reads what's on the screen and drives the keyboard and mouse.

## Language models

Two API formats work:

- `openai` (`/chat/completions`): almost every provider has it, and so do most local model servers.
- `anthropic` (`/v1/messages`).

Put the base URL, API key and model name in `.env`. The model needs tool calling (function calling) for reminders and
memos, and vision if you want it to look at pictures. See [Configuration](docs/en/configuration.md#language-model).

## Deployment

You need an x86_64 machine (an ordinary Intel or AMD processor) that runs Docker (a Linux server, a NAS, or a computer
with Docker Desktop; 4 GB of RAM or more), a spare WeChat account and an API key for a language model. Then follow
[Deployment](docs/en/installation.md) step by step.

## Docs

- [Deployment](docs/en/installation.md): servers, NAS (Synology step by step), computers
- [Configuration](docs/en/configuration.md): model, voice, who it answers, permissions, speaking style
- [Usage](docs/en/usage.md): what you can ask it
- [Phone app and web app](docs/en/phone-app.md): download the Android app, or use the web app
- [Security and privacy](docs/en/security.md): where data is kept and sent, who can connect
- [Development](docs/en/development.md): internals, tests, contributing
- [Troubleshooting](docs/en/troubleshooting.md)
- [Changelog](CHANGELOG.en.md): what changed in each version

## Cost

You pay the model provider; a small model is plenty for everyday chat.
For voice, [breezeblue.ai](https://breezeblue.ai) gives you credits for checking in each day, which is about enough
for one person.
