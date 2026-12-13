# 手机 APP（安卓 / iPhone）

[English](../en/phone-app.md) · 中文

在手机上可以看和改提醒、定时任务、备忘录，看聊天记录，给联系人标身份，管理主人和其他人的权限。
安卓装一个 APK；iPhone 用网页版，功能一样，添加到主屏幕后打开就像普通 App。

几个页面：

- 提醒：按今天、明天、日期分组。新建、修改、删除，可以发给任何好友或群里的某个人，可以重复（每天、工作日、每周、
  每月、自选星期几），也可以每天内容不同。安卓版还能从手机日历导入。
- 备忘：按人分组，能搜索、删除，也能自己记一条。点 ⏰ 能把一条备忘直接设成提醒。
- 对话：每个会话的聊天记录，包括机器人做过什么。
- 联系人：给每个人设身份和备注，看机器人记得关于他的哪些事，同步微信通讯录。
- 设置：连接状态、主人、回复谁、其他人能用什么、语音额度，「关于」里有版本号。

## 先设置 Tailscale

手机通过 [Tailscale](https://tailscale.com) 连到机器人。它是一个私人组网工具，只有你自己的设备能连进来，不用开放任何端口。

1. 注册 Tailscale（个人免费）。
2. 手机上装 Tailscale（安卓在应用商店或 Google Play，iPhone 在 App Store），登录同一个账号。
   编译 APK 的电脑最好也装上，编译时能自动读出你的 tailnet 地址。
3. 在 Tailscale 后台的 DNS 页面确认 MagicDNS 和 HTTPS 证书是开着的（一般默认就开着）。
4. 建议在后台 Settings → Keys 生成一个 auth key，填进 `.env` 的 `TS_AUTHKEY`。
   不填也行，第一次启动后运行 `docker logs wechat-bot-tailscale`，用浏览器打开里面的登录链接批准一下。
5. `docker compose up -d` 之后，`wechat-bot-tailscale` 容器会以 `TS_HOSTNAME`（默认 `wechat-bot`）的名字加入你的 tailnet。
   手机访问 `https://wechat-bot.<你的tailnet>.ts.net` 就能连到机器人，这个地址只有你 tailnet 里的设备能打开。

不想用 Tailscale、手机和机器人又在同一个局域网里的话，可以在 `.env` 里设 `APP_BIND=0.0.0.0`，
手机打开 `http://<机器的IP>:8810` 用网页版。出了家门就连不上了。

## 安卓

### 编译 APK

不用装 Android Studio，在 Docker 里编译：

```powershell
powershell -ExecutionPolicy Bypass -File android\build.ps1      # Windows
```

```sh
sh android/build.sh                                              # Linux / macOS
```

第一次会先构建编译环境（下载 Android SDK，大约 1.5 GB），要几分钟。

脚本会把服务器地址（`https://<TS_HOSTNAME>.<tailnet>.ts.net`）和 `.env` 里的 `APP_TOKEN` 一起写进 APK，装好打开就能连上。
电脑没装 Tailscale 的话地址会留空，第一次打开时在「设置 → 手动修改连接」里填；
也可以先设 `$env:APP_SERVER="https://..."`（Linux 上 `APP_SERVER=https://... sh android/build.sh`）再编译。

编译好的文件是项目根目录下的 `wechat-bot.apk`。签名用的密钥存在 Docker 卷 `android-debug-key` 里，别删，
删了以后的新版本就没法直接覆盖安装，只能先卸载旧的。

APK 里有你的访问口令，只装在自己的手机上，不要发给别人。别人想用，让他们用自己的 `.env` 编译。

### 安装

把 `wechat-bot.apk` 传到手机上（数据线、网盘、自己微信的文件传输助手都行），打开安装，手机会问要不要允许安装未知应用。
开着 Tailscale 打开 APP 就能用。从日历导入提醒时会申请日历权限。

## iPhone（网页版）

iPhone 装不了 APK，用网页版。网页版就是机器人后台自带的，不用编译，也不用上架 App Store。
除了不能从日历导入提醒，其他都和安卓版一样。电脑、iPad 的浏览器也能用。

1. iPhone 上装好 Tailscale，登录同一个账号并保持连接。
2. 在部署的机器上运行下面的命令，它会打印一个登录链接，样子是 `https://<TS_HOSTNAME>.<tailnet>.ts.net/#token=...`：

   ```sh
   sh scripts/web-link.sh                                              # Linux / macOS / NAS
   ```

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\web-link.ps1      # Windows
   ```

   没法运行脚本的话就自己拼：`https://<TS_HOSTNAME>.<你的tailnet>.ts.net/#token=<.env 里的 APP_TOKEN>`。
   tailnet 的名字在 Tailscale 后台的 DNS 页面能看到。
3. 把链接发到 iPhone 上，用隔空投送、iCloud 备忘录，或者用你自己的微信发给文件传输助手都行。
   链接里带着访问口令，不过只有在你的 tailnet 里才打得开，别人拿到也没用。
4. 在 iPhone 上用 Safari 打开这个链接，会自动登录。
5. 点 Safari 下面的分享按钮，选「添加到主屏幕」，名字可以在这里改。以后从主屏幕打开就是全屏的，和普通 App 一样。
6. 有的 iOS 版本里，主屏幕上的网页和 Safari 不共用登录状态，第一次从主屏幕打开时又要口令。把整条链接粘贴进去点「连接」就好，只要一次。

「设置 → 连接 → 退出」会清掉这台设备上保存的口令。要让所有设备都退出，就换掉 `.env` 里的 `APP_TOKEN`，
再运行 `docker compose up -d brain`（安卓 APK 也要重新编译）。

安卓手机其实也可以不装 APK，用 Chrome 打开链接，在菜单里「添加到主屏幕」。

## 换名字和图标

不想叫「WeChat Bot」，或者想换成自己的头像，可以这样改。

安卓：在 `android/custom/res/` 下放这两个文件，编译时会用它们换掉默认的：

```
android/custom/res/values/strings.xml                       名字
android/custom/res/drawable-nodpi/ic_launcher_avatar.png    图标，正方形 PNG，432×432 左右
```

`strings.xml` 的写法：

```xml
<resources>
    <string name="app_name">小助手</string>   <!-- 桌面上显示的名字 -->
    <string name="bot_name">小助</string>     <!-- APP 里怎么称呼机器人，比如“小助回复谁” -->
</resources>
```

网页版：在 `brain/web-custom/` 下放同名的文件，它们比 `brain/web/` 里默认的优先，刷新一下网页就生效：

```
brain/web-custom/manifest.webmanifest   名字：复制 brain/web/manifest.webmanifest，改 name 和 short_name
brain/web-custom/apple-touch-icon.png   iPhone 主屏幕图标，180×180 的 PNG
brain/web-custom/icon-192.png           其他浏览器用的图标，192×192
brain/web-custom/icon-512.png           512×512
```

网页里对机器人的称呼用的是 `.env` 里的 `BOT_NAME`。已经加到主屏幕的图标不会自己更新，删掉重新添加一次就行。

## 机器人换了地方

把机器人搬到另一台机器时，只要用同一个 `TS_HOSTNAME`，并且带上 Tailscale 的数据（见 [部署](installation.md#搬到另一台机器)），
手机上什么都不用改。要连别的地址：安卓在「设置 → 手动修改连接」里改，或者重新编译；网页版直接打开新地址。
