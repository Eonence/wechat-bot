# Phone app (Android / iPhone)

English · [中文](../zh-CN/phone-app.md)

On your phone you can view and edit reminders, scheduled tasks and memos, read chat history, give contacts a role,
and manage owners and what others may use. Android gets an APK; iPhone uses the web version, which does the same and,
added to the home screen, opens like a normal app. The interface is in Chinese.

The pages:

- 提醒 Reminders: grouped by today, tomorrow and date. Create, edit, delete; send to any friend or to someone in a
  group; repeat daily, on weekdays, weekly, monthly or on chosen days, with a different text per day if you like.
  The Android app can also import from the phone's calendar.
- 备忘 Memos: grouped by person, searchable, deletable; add your own. Tap ⏰ to turn a memo into a reminder.
- 对话 Chats: each chat's history, including what the bot did.
- 联系人 Contacts: a role and a note for each person, what the bot remembers about them, syncing WeChat's contact list.
- 设置 Settings: connection, owners, who it answers, what others may use, voice budget, and the version under 关于 (About).

## Set up Tailscale first

The phone reaches the bot through [Tailscale](https://tailscale.com), a private network that only your own devices can
join. No ports are opened to the internet.

1. Sign up for Tailscale (free for personal use).
2. Install Tailscale on the phone (Google Play or App Store) and log in with the same account. It helps to install it
   on the computer that builds the APK as well, so the build can read your tailnet's address.
3. On the DNS page of the admin console, check that MagicDNS and HTTPS certificates are on (they usually are).
4. Ideally create an auth key under Settings → Keys and put it in `TS_AUTHKEY` in `.env`. Without one, run
   `docker logs wechat-bot-tailscale` after the first start and open the login link it prints.
5. After `docker compose up -d`, the `wechat-bot-tailscale` container joins your tailnet as `TS_HOSTNAME` (default
   `wechat-bot`), and `https://wechat-bot.<your-tailnet>.ts.net` reaches the bot from your phone. Only devices in your
   tailnet can open it.

If you'd rather not use Tailscale and the phone is on the same network as the bot, set `APP_BIND=0.0.0.0` in `.env` and
open `http://<machine-ip>:8810` for the web version. It won't work away from home, of course.

## Android

### Build the APK

No Android Studio needed; it builds in Docker:

```powershell
powershell -ExecutionPolicy Bypass -File android\build.ps1      # Windows
```

```sh
sh android/build.sh                                              # Linux / macOS
```

The first run builds the build environment (it downloads the Android SDK, about 1.5 GB) and takes a few minutes.

The script writes the server address (`https://<TS_HOSTNAME>.<tailnet>.ts.net`) and `APP_TOKEN` from `.env` into the APK,
so it connects right after installing. Without Tailscale on the computer the address stays empty; enter it in the app
under 设置 → 手动修改连接, or build with `$env:APP_SERVER="https://..."` (Linux: `APP_SERVER=https://... sh android/build.sh`).

The result is `wechat-bot.apk` in the project folder. The signing key lives in the Docker volume `android-debug-key`;
keep it, or later versions won't install over the old app and you'll have to uninstall first.

The APK contains your access code. Install it on your own phone only; anyone else should build one with their own `.env`.

### Install

Copy `wechat-bot.apk` to the phone (cable, cloud drive, your own WeChat's File Transfer) and open it; the phone asks
whether to allow installing unknown apps. With Tailscale on, open the app and it connects. Importing from the calendar
asks for calendar permission.

## iPhone (web version)

An iPhone can't install the APK, so it uses the web version. The bot serves it itself: nothing to build and no App
Store. It does everything the Android app does except calendar import, and any browser on a computer or iPad works too.

1. Install Tailscale on the iPhone, log in with the same account and keep it connected.
2. On the machine running the bot, print the login link (it looks like `https://<TS_HOSTNAME>.<tailnet>.ts.net/#token=...`):

   ```sh
   sh scripts/web-link.sh                                              # Linux / macOS / NAS
   ```

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\web-link.ps1      # Windows
   ```

   If you can't run the script, build it yourself: `https://<TS_HOSTNAME>.<your-tailnet>.ts.net/#token=<APP_TOKEN from .env>`.
   The tailnet name is on the DNS page of the Tailscale admin console.
3. Get the link onto the iPhone: AirDrop, iCloud Notes, or your own WeChat's File Transfer. It contains your access
   code, but it only opens inside your tailnet, so nobody else can use it.
4. Open the link in Safari on the iPhone. It logs in.
5. Tap Safari's Share button and choose Add to Home Screen (you can rename it there). From then on, open it from the
   home screen: full screen, like any app.
6. On some iOS versions home-screen web apps don't share Safari's login, so the first launch asks for the code again.
   Paste the whole link and tap 连接. Only once.

设置 → 连接 → 退出 removes the saved code from that device. To log out every device, change `APP_TOKEN` in `.env` and
run `docker compose up -d brain` (and rebuild the Android APK).

Android phones can skip the APK too: open the link in Chrome and choose Add to Home screen from the menu.

## Your own name and icon

If you don't want "WeChat Bot", or want your own picture as the icon:

Android: put these files in `android/custom/res/` and builds use them instead of the defaults:

```
android/custom/res/values/strings.xml                       name
android/custom/res/drawable-nodpi/ic_launcher_avatar.png    icon, square PNG, about 432×432
```

```xml
<resources>
    <string name="app_name">My Helper</string>   <!-- name on the home screen -->
    <string name="bot_name">小助</string>         <!-- what the app's texts call the bot -->
</resources>
```

Web version: put files with the same names in `brain/web-custom/`. They take priority over the
defaults in `brain/web/`; reload the page to see them:

```
brain/web-custom/manifest.webmanifest   name: copy brain/web/manifest.webmanifest, change name and short_name
brain/web-custom/apple-touch-icon.png   iPhone home-screen icon, 180×180 PNG
brain/web-custom/icon-192.png           icon for other browsers, 192×192
brain/web-custom/icon-512.png           512×512
```

The pages call the bot by `BOT_NAME` from `.env`. An icon already on the home screen doesn't update; remove it and add it again.

## When the bot moves

When the bot moves to another machine with the same `TS_HOSTNAME` and its Tailscale data (see
[Deployment](installation.md#moving-to-another-machine)), nothing changes on the phone. To connect
somewhere else: in the Android app use 设置 → 手动修改连接 or rebuild; for the web version just open the new address.
