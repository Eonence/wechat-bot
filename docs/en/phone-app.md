# Phone app and web app

[中文](../zh-CN/phone-app.md) · English

On your phone you can view and edit reminders, scheduled tasks and memos, read chat history, give contacts a role,
and manage owners and what others may use. There are two ways, with the same features; pick one:

| Way | Works on | Notes |
| --- | --- | --- |
| [The APK](#the-apk) | Android phones | Download and install; can also import reminders from the phone's calendar |
| [The web app](#the-web-app) | Android phones, iPhones, browsers on computers and tablets | Nothing to install; added to the home screen it opens like a normal app |

The interface is in Chinese. The pages:

- 提醒 Reminders: grouped by today, tomorrow and date. Create, edit, delete; send to any friend or to someone in a
  group; repeat daily, on weekdays, weekly, monthly or on chosen days, with a different text per day if you like.
  The APK can also import from the phone's calendar.
- 备忘 Memos: grouped by person, searchable, deletable; add your own. Tap ⏰ to turn a memo into a reminder.
- 对话 Chats: each chat's history, including what the bot did.
- 联系人 Contacts: a role and a note for each person, what the bot remembers about them, syncing WeChat's contact list.
- 设置 Settings: connection, owners, who it answers, what others may use, voice budget, and the version under 关于 (About).

## Set up Tailscale first

The phone reaches the bot through [Tailscale](https://tailscale.com), a private network that only your own devices can
join. No ports are opened to the internet.

1. Sign up for Tailscale (free for personal use).
2. Install Tailscale on the phone (Google Play or App Store) and log in with the same account.
3. On the DNS page of the Tailscale admin console, check that MagicDNS (devices reach each other by name) and HTTPS
   Certificates are on. They usually are.
4. Ideally create an auth key under Settings → Keys and put it in `TS_AUTHKEY` in `.env`. Without one, run
   `docker logs wechat-bot-tailscale` after the first start and open the login link it prints.
5. After `docker compose up -d`, the `wechat-bot-tailscale` container joins your Tailscale network as `TS_HOSTNAME` (default
   `wechat-bot`), and `https://wechat-bot.<Tailnet DNS name>` reaches the bot from your phone. Only devices signed in
   to your Tailscale account can open it. To find the full address, see [Installation](installation.md#finding-your-tailscale-address).

If you'd rather not use Tailscale and the phone is on the same network as the bot, set `APP_BIND=0.0.0.0` in `.env` and
open `http://<machine-ip>:8810` in the phone's browser for the web app. It won't work away from home, and the APK
can't use such an address.

## The APK

For Android phones only.

1. Open the [download page](https://github.com/Eonence/wechat-bot/releases/latest) and download `wechat-bot-<version>.apk`.
2. Copy it to the phone (cable, cloud drive, your own WeChat's File Transfer) and open it; the phone asks whether to
   allow installing unknown apps.
3. Turn on Tailscale and open the app. The first time, it asks for two things:
   - Address: `https://<TS_HOSTNAME>.<Tailnet DNS name>`, for example `https://wechat-bot.tail1234.ts.net`
     ([how to find it](installation.md#finding-your-tailscale-address)).
   - Access code: the characters after `APP_TOKEN=` in the `.env` file in the bot's folder; open `.env` in a text
     editor to see it.

   If you have the [login link](#the-web-app), copy it and tap 粘贴登录链接 (paste login link) in the app to fill in both.
4. Tap 保存并连接 (save and connect). Once it connects, you're done. Importing from the calendar asks for calendar permission.

The app only connects to `https://` addresses, that is, the Tailscale address.

For a new version, download the new APK and install it over the old one; your settings stay. If it won't install
because of a signature conflict, uninstall the old app first, then enter the address and code again.

## The web app

The bot serves the web app itself: nothing to install. It works on Android phones, iPhones, and in browsers on
computers and tablets, and does everything the APK does except calendar import.

1. Make the login link. It looks like `https://<TS_HOSTNAME>.<Tailnet DNS name>/#token=<access code>`: take the address
   ([how to find it](installation.md#finding-your-tailscale-address)), add `/#token=`, then the characters after
   `APP_TOKEN=` in `.env`. If you use the command line, the script below prints it for you on the machine running the bot:

   ```sh
   sh scripts/web-link.sh                                              # Linux / macOS / NAS
   ```

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\web-link.ps1      # Windows
   ```

2. Get the link onto the phone: your own WeChat's File Transfer, or AirDrop / iCloud Notes on an iPhone. It contains
   your access code, but it only opens on devices signed in to your Tailscale account, so nobody else can use it.
3. With Tailscale on, open the link in the phone's browser (Safari on iPhone, Chrome on Android). It logs in.
4. Add it to the home screen; from then on it opens full screen, like any app:
   - iPhone: tap Safari's Share button and choose Add to Home Screen (you can rename it there).
   - Android: open Chrome's menu (top right) and choose Add to Home screen (Install app in some versions).
5. On some iOS versions home-screen web apps don't share Safari's login, so the first launch asks for the code again.
   Paste the whole link and tap 连接. Only once.

设置 → 连接 → 退出 in the web app removes the saved code from that device. To log out every device, change `APP_TOKEN`
in `.env` and run `docker compose up -d brain`. Then enter the new code in the APK under 设置 → 手动修改连接, and log in
to the web app with the new link.

### Your own name and icon

The web app can use your own name and icon: put files with the same names in `brain/web-custom/`. They take priority
over the defaults in `brain/web/`; reload the page to see them:

```
brain/web-custom/manifest.webmanifest   name: copy brain/web/manifest.webmanifest, change name and short_name
brain/web-custom/apple-touch-icon.png   iPhone home-screen icon, 180×180 PNG
brain/web-custom/icon-192.png           icon for other browsers, 192×192
brain/web-custom/icon-512.png           512×512
```

The pages call the bot by `BOT_NAME` from `.env`. An icon already on the home screen doesn't update; remove it and add it again.

## When the bot moves

When the bot moves to another machine with the same `TS_HOSTNAME` and its Tailscale data (see
[Deployment](installation.md#moving-to-another-machine)), nothing changes on the phone. To connect somewhere else: in
the APK use 设置 → 手动修改连接; for the web app just open the new address.
