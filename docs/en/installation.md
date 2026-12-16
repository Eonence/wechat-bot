# Deployment

[中文](../zh-CN/installation.md) · English

Deployment takes three steps. For step 2, **pick one** of the three ways that fits your machine and skip the others:

1. [Prepare the settings](#step-1-prepare-the-settings): get the code, create and fill in `.env`
2. [Start it](#step-2-start-it-pick-one): one of three ways
3. [Log in to WeChat and make yourself the owner](#step-3-log-in-to-wechat-and-make-yourself-the-owner)

Which way for step 2:

| Your machine | Use |
| --- | --- |
| A Linux server, a NAS you can SSH into, a computer with Docker Desktop | [Way 1: command line](#way-1-command-line) |
| A NAS you manage through a web page (Synology, ZSpace, UGREEN, fnOS, QNAP…) whose Docker can build images | [Way 2: the NAS's Docker page](#way-2-the-nass-docker-page) |
| A NAS whose Docker can't build images | [Way 3: build on a computer, import on the NAS](#way-3-build-on-a-computer-import-on-the-nas) |

"Building images" means Docker installs WeChat and the bot itself from the project's files. Not sure whether your NAS
can? Try way 2 first and switch to way 3 if it fails.

Updating, stopping and moving to another machine later are under [Later on](#later-on) at the end.

## Before you start

- An x86_64 machine with Docker (including Compose) and 4 GB of RAM or more; WeChat alone takes over 1 GB.
  It has only been tested on x86_64 so far. ARM machines (Raspberry Pi, Apple-silicon Macs, ARM-based NAS) haven't been
  tested and the image installs the x86_64 build of WeChat, so they can't run it for now.
  To keep the bot online, use a machine that stays on.
- A WeChat account, preferably a spare one. Logging in here signs it out of WeChat on any other computer.
- An API key for a language model, plus its base URL and model name (from your provider's docs).
- For the phone app, or if the bot isn't on a machine next to you: a [Tailscale](https://tailscale.com) account
  (free for personal use). See [Phone app](phone-app.md).

The first build downloads a bit over 1 GB; allow about half an hour in total.

---

## Step 1: prepare the settings

Where to do this:

- Way 1: on the machine that will run the bot.
- Ways 2 and 3: on your own computer. Upload the whole folder to the NAS afterwards; you can't run scripts from a
  NAS's web page.

### 1. Get the code

```sh
git clone https://github.com/Eonence/wechat-bot.git
cd wechat-bot
```

No git? On the GitHub page click Code → Download ZIP, unzip it and work in the unzipped folder.

### 2. Create .env

```sh
sh scripts/setup.sh                                          # Linux / macOS
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # Windows
```

It copies `.env.example` to `.env` and generates a few random values: the token between WeChat and the brain, the phone
access code, the remote-screen password, and a fixed "device identity" (hostname and MAC address, which is how WeChat
recognizes the same computer). Running it again never overwrites values that are already there.

### 3. Fill in .env

Open `.env` in a text editor and set at least these:

```ini
LLM_API_FORMAT=openai             # or anthropic
LLM_BASE_URL=https://...          # your provider's base URL, usually ending in /v1
LLM_API_KEY=...
LLM_MODEL=...                     # model name from your provider's docs
BOT_TZ=Europe/London              # your time zone; reminders use it
BOT_PRIVATE_CHATS=Alice,Bob       # private chats it answers, * for all (you can change this on your phone later)
BOT_GROUPS=Family                 # groups where it answers when @-mentioned, * for all
```

With the openai format, if you want web search, uncomment these two lines. They also start a private search service
(SearXNG) just for the bot:

```ini
COMPOSE_PROFILES=search
SEARCH_URL=http://search:8080
```

Everything else (voice, ban risk, speaking style…) is in [Configuration](configuration.md). `.env` holds secrets: don't
upload it anywhere public or send it to anyone.

---

## Step 2: start it (pick one)

### Way 1: command line

For Linux servers, a NAS you can SSH into, or a computer with Docker Desktop. In the project folder run:

```sh
docker compose up -d --build
```

The first run builds two images and takes ten minutes or so; after that it starts in seconds. Check that everything is up:

```sh
docker compose ps
docker logs -f wechat-bot-brain
```

Once the log shows a line like `WeChat Bot 1.0.0 listening on :8800` (with your version), it's running.

Go on to [step 3](#step-3-log-in-to-wechat-and-make-yourself-the-owner).

### Way 2: the NAS's Docker page

If your NAS's Docker app has a "Project" or "Compose" page and can build images, it can use the project's
`docker-compose.yml` directly. Synology below; other brands look different but work the same way.

#### Synology

Requirements:

- DSM 7.2 or later. Container Manager's Project feature arrived in 7.2; the version is under Control Panel → Info Center → General.
- An Intel or AMD CPU (Control Panel → Info Center → General → "CPU"), usually the "+" models such as DS224+, DS423+, DS923+.
  ARM models (the j series, DS223, DS124 and so on) can't run it for now (it has only been tested on x86_64).
- 4 GB of RAM or more is safer.

Steps:

1. Package Center → search "Container Manager" → Install. It creates a shared folder called `docker`.
2. Copy the folder from step 1 to the NAS: type `\\<nas-ip>\docker` in Windows Explorer's address bar (on a Mac,
   Finder → Go → Connect to Server → `smb://<nas-ip>/docker`), copy the folder in and rename it `wechat-bot`.
   Make sure `.env` comes along. File Station uploads work too.
3. Container Manager → Project → Create: name it `wechat-bot` and set the path to `docker/wechat-bot`. The folder
   already has a `docker-compose.yml`, so it asks whether to use it: say yes and leave it as it is. Skip the web portal
   (Web Station) settings, tick "Start the project once it is created", and finish.
4. The NAS now builds the images. The log window runs for a while and ends with `Exit Code: 0`. Under Project →
   `wechat-bot` → Container you'll see `wechat-bot`, `wechat-bot-brain` and `wechat-bot-tailscale` running.

If a log says `Permission denied`, Synology's folder permissions are blocking the programs in the containers (they run
as an ordinary user with the number 1000). Turn on SSH for a moment under Control Panel → Terminal & SNMP, log in with an administrator account and
run `sudo chown -R 1000:1000 /volume1/docker/wechat-bot/bot /volume1/docker/wechat-bot/brain`, then restart the
project. You can switch SSH off again afterwards.

#### ZSpace, UGREEN, fnOS, QNAP

Look for "Compose" or "Project" in the Docker app and do the same: upload the whole folder with its finished `.env`
and create the project from the `docker-compose.yml` inside it.

Two common snags:

- Some NAS don't accept relative paths like `./bot`; replace `./` in `docker-compose.yml` with the folder's full path on the NAS.
- Some can't build images; use [way 3](#way-3-build-on-a-computer-import-on-the-nas) instead.

Go on to [step 3](#step-3-log-in-to-wechat-and-make-yourself-the-owner).

### Way 3: build on a computer, import on the NAS

When the NAS can't build images itself, build them on a computer with Docker, pack them into a bundle and import that
on the NAS. The computer you used in step 1 is fine.

1. Build the images in the project folder: `docker compose build`
2. Pack them, giving the full path the folder will have on the NAS (on Synology usually `/volume1/docker/wechat-bot`):

   ```powershell
   powershell -ExecutionPolicy Bypass -File nas\pack.ps1 -NasPath "/volume1/docker/wechat-bot"
   ```

   Linux / macOS: `sh nas/pack.sh /volume1/docker/wechat-bot`

3. Copy everything in `nas-bundle/wechat-bot/` to that folder on the NAS and import the three tars in `images/` in the
   Docker app (Synology: Container Manager → Image → Import → Add From File).
4. Create the project from the bundle's `docker-compose.yml` and start it. `wechat-bot-restore` stops soon after; that's
   expected, it only prepares the data on the first start.

Go on to [step 3](#step-3-log-in-to-wechat-and-make-yourself-the-owner).

---

## Step 3: log in to WeChat and make yourself the owner

### 1. Log in to WeChat

WeChat runs inside a container, so you log in through its remote screen in a browser:

- On the machine running the bot: <http://localhost:6080/vnc.html>
- From another device on your local network (e.g. the bot is on a NAS): set `VNC_BIND=0.0.0.0` in `.env`, restart, then open `http://<machine-ip>:6080/vnc.html`
- With Tailscale: `https://<TS_HOSTNAME>.<Tailnet DNS name>:8443/vnc.html` (see [Finding your Tailscale address](#finding-your-tailscale-address) below)

Click Connect, enter `VNC_PASSWORD` from `.env`, and scan the QR code with the phone of the **bot's** WeChat account.

The login is kept, so rebuilding the containers doesn't mean scanning again. WeChat does ask for a confirmation on the
bot's phone every time it restarts. A newly logged-in device doesn't get your old chat history; that's WeChat's rule.

#### Finding your Tailscale address

The address has two parts, for example `https://wechat-bot.tail1234.ts.net`:

- `wechat-bot`: the machine name, which is `TS_HOSTNAME` in `.env` (default `wechat-bot`).
- `tail1234.ts.net`: your Tailnet DNS name. Sign in to the Tailscale admin console and open the DNS page
  (<https://login.tailscale.com/admin/dns>); it's the value under "Tailnet DNS name".

Add `:8443/vnc.html` for the remote screen; the phone app and the web app use the address as it is.

### 2. Make yourself the owner

The owner can use everything, has no daily limit and sees everyone's reminders. Owners are recognized by WeChat ID
only, so nobody can pretend to be you by changing their nickname.

- Way 1: on the machine running the bot, run `sh scripts/bind-owner.sh` (Windows: `powershell -ExecutionPolicy Bypass -File scripts\bind-owner.ps1`).
- Ways 2 and 3: you can't run scripts on the NAS, so use 设置 → 主人 → 添加主人 in the phone app or web app. No app
  yet? Set `APP_BIND=0.0.0.0` in `.env` and open the web app at `http://<nas-ip>:8810` on your local network.

Either way you get a 6-digit code that's valid for 10 minutes. From **your own** WeChat, send the bot `绑定 123456`
(with your code) in a private chat.

### 3. Try it

Message the bot from your own WeChat: "你好，你能做什么", "明天下午三点提醒我交报告", "Remind me to call my mother at 6pm",
"What's in the news today?". More in [Usage](usage.md).

To manage reminders and memos from your phone, carry on with [Phone app](phone-app.md).

---

## Later on

### Updating

See what changed in the [changelog](../../CHANGELOG.en.md) first. The version you're running is under 设置 → 关于
(Settings → About) in the phone app or web app.

| If you used | Update by |
| --- | --- |
| Way 1 | `git pull` in the project folder, then `docker compose up -d --build` |
| Way 2 | Copying the new version's files over the ones on the NAS (keep your `.env`), then Stop → Build → Start in the project |
| Way 3 | Updating the code on the computer, running `docker compose build` and the pack script again, importing the new images on the NAS and restarting the project |

The data lives in Docker volumes and stays.

For an update that only touches the `brain/` folder (the changelog says so), there's nothing to build and WeChat keeps
running: replace the `brain` folder and restart just the `wechat-bot-brain` container. Leave the other containers
alone; every WeChat restart needs a tap on the phone.

### Stopping and removing

```sh
docker compose stop              # stop
docker compose down              # remove the containers, keep the data volumes
docker compose down -v           # remove the data too: WeChat login, history, reminders, memory, all gone
```

On a NAS, Stop or Delete the project in the Docker app does the same; deleting usually asks whether to remove the data
volumes as well.

### Moving to another machine

The pack script in `nas/` can also move a running bot together with its data (WeChat login, chat history, reminders,
memory, Tailscale identity). On the old machine run the way 3 pack command with `-Data` added (`--data` for
`pack.sh`): it stops the bot there first and packs the data too. The old machine has to be able to run commands, such
as a computer or a server you can SSH into. On the new machine, import and start it as in steps 3 and 4 of way 3.

The same WeChat account and the same `TS_HOSTNAME` must never run on two machines at once. Once the new place works,
remove the old one.

If something goes wrong, see [Troubleshooting](troubleshooting.md).
