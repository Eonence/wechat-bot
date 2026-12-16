# 手机 APP 和网页版

中文 · [English](../en/phone-app.md)

在手机上可以看和改提醒、定时任务、备忘录，看聊天记录，给联系人标身份，管理主人和其他人的权限。
有两种用法，功能一样，挑一种就行：

| 用法 | 能在哪用 | 说明 |
| --- | --- | --- |
| [APK 安装包](#apk-安装包) | 安卓手机 | 下载安装就行，还能从手机日历导入提醒 |
| [网页版](#网页版) | 安卓手机、iPhone，电脑和平板的浏览器 | 不用安装，添加到主屏幕后打开就像普通 App |

几个页面：

- 提醒：按今天、明天、日期分组。新建、修改、删除，可以发给任何好友或群里的某个人，可以重复（每天、工作日、每周、
  每月、自选星期几），也可以每天内容不同。APK 还能从手机日历导入。
- 备忘：按人分组，能搜索、删除，也能自己记一条。点 ⏰ 能把一条备忘直接设成提醒。
- 对话：每个会话的聊天记录，包括机器人做过什么。
- 联系人：给每个人设身份和备注，看机器人记得关于他的哪些事，同步微信通讯录。
- 设置：连接状态、主人、回复谁、其他人能用什么、语音额度，「关于」里有版本号。

## 先设置 Tailscale

手机通过 [Tailscale](https://tailscale.com) 连到机器人。它是一个私人组网工具，只有你自己的设备能连进来，不用开放任何端口。

1. 注册 Tailscale（个人免费）。
2. 手机上装 Tailscale（安卓在应用商店或 Google Play，iPhone 在 App Store），登录同一个账号。
3. 在 Tailscale 网页后台的 DNS 页面，确认 MagicDNS（让设备能用名字互相访问）和 HTTPS Certificates 是开着的，一般默认就开着。
4. 建议在后台 Settings → Keys 生成一个 auth key，填进 `.env` 的 `TS_AUTHKEY`。
   不填也行，第一次启动后运行 `docker logs wechat-bot-tailscale`，用浏览器打开里面的登录链接批准一下。
5. `docker compose up -d` 之后，`wechat-bot-tailscale` 容器会以 `TS_HOSTNAME`（默认 `wechat-bot`）的名字加入你的 Tailscale 网络。
   手机访问 `https://wechat-bot.<Tailnet DNS name>` 就能连到机器人，这个地址只有登录了你 Tailscale 账号的设备能打开。
   完整地址怎么查，见 [部署](installation.md#tailscale-地址怎么查)。

不想用 Tailscale、手机和机器人又在同一个局域网里的话，可以在 `.env` 里设 `APP_BIND=0.0.0.0`，
手机浏览器打开 `http://<机器的IP>:8810` 用网页版。出了家门就连不上了，APK 也连不了这种地址。

## APK 安装包

只能装在安卓手机上。

1. 打开 [下载页面](https://github.com/Eonence/wechat-bot/releases/latest)，下载 `wechat-bot-<版本号>.apk`。
2. 传到手机上（数据线、网盘、自己微信的文件传输助手都行），打开安装，手机会问要不要允许安装未知应用。
3. 打开 Tailscale，再打开 APP。第一次会让你填两样东西：
   - 地址：`https://<TS_HOSTNAME>.<Tailnet DNS name>`，比如 `https://wechat-bot.tail1234.ts.net`（[怎么查](installation.md#tailscale-地址怎么查)）。
   - 访问口令：机器人文件夹里 `.env` 文件中 `APP_TOKEN=` 后面那串字符，用记事本打开 `.env` 就能看到。

   有 [登录链接](#网页版) 的话，复制后在 APP 里点「粘贴登录链接」，两样一次填好。
4. 点「保存并连接」，连上就能用了。从日历导入提醒时，APP 会申请日历权限。

APP 只能连 `https://` 开头的地址，也就是 Tailscale 的地址。

出了新版本，下载新的安装包直接覆盖安装，填过的设置都还在。
装不上、提示签名冲突的话，先卸载旧的再装，然后重新填一次地址和口令。

## 网页版

网页版是机器人后台自带的，不用安装。安卓手机、iPhone，还有电脑、平板的浏览器都能用。
除了不能从日历导入提醒，其他都和 APK 一样。

1. 准备登录链接，样子是 `https://<TS_HOSTNAME>.<Tailnet DNS name>/#token=<访问口令>`：
   在地址（[怎么查](installation.md#tailscale-地址怎么查)）后面加上 `/#token=`，再接上 `.env` 里 `APP_TOKEN=` 后面那串字符。
   会用命令行的话，也可以在部署机器人的机器上运行下面的命令，它会直接打印出来：

   ```sh
   sh scripts/web-link.sh                                              # Linux / macOS / NAS
   ```

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\web-link.ps1      # Windows
   ```

2. 把链接发到手机上，用自己微信的文件传输助手、iPhone 的隔空投送或 iCloud 备忘录都行。
   链接里带着访问口令，不过只有登录了你 Tailscale 账号的设备才打得开，别人拿到也没用。
3. 手机上开着 Tailscale，用浏览器打开这个链接（iPhone 用 Safari，安卓用 Chrome），会自动登录。
4. 添加到主屏幕，以后从主屏幕打开就是全屏的，和普通 App 一样：
   - iPhone：点 Safari 下面的分享按钮，选「添加到主屏幕」，名字可以在这里改。
   - 安卓：点 Chrome 右上角的菜单，选「添加到主屏幕」（有的版本叫「安装应用」）。
5. 有的 iOS 版本里，主屏幕上的网页和 Safari 不共用登录状态，第一次从主屏幕打开时又要口令。把整条链接粘贴进去点「连接」就好，只要一次。

网页版「设置 → 连接 → 退出」会清掉这台设备上保存的口令。要让所有设备都退出，就换掉 `.env` 里的 `APP_TOKEN`，
再运行 `docker compose up -d brain`。之后 APP 要在「设置 → 手动修改连接」里填新口令，网页版用新链接重新登录。

### 换名字和图标

网页版可以换成自己的名字和图标：在 `brain/web-custom/` 下放同名的文件，它们比 `brain/web/` 里默认的优先，刷新一下网页就生效：

```
brain/web-custom/manifest.webmanifest   名字：复制 brain/web/manifest.webmanifest，改 name 和 short_name
brain/web-custom/apple-touch-icon.png   iPhone 主屏幕图标，180×180 的 PNG
brain/web-custom/icon-192.png           其他浏览器用的图标，192×192
brain/web-custom/icon-512.png           512×512
```

网页里对机器人的称呼用的是 `.env` 里的 `BOT_NAME`。已经加到主屏幕的图标不会自己更新，删掉重新添加一次就行。

## 机器人换了地方

把机器人搬到另一台机器时，只要用同一个 `TS_HOSTNAME`，并且带上 Tailscale 的数据（见 [部署](installation.md#搬到另一台机器)），
手机上什么都不用改。要连别的地址：APP 在「设置 → 手动修改连接」里改；网页版直接打开新地址。
