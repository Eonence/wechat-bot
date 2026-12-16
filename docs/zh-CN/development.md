# 开发

中文 · [English](../en/development.md)

## 工作原理

在 Docker 里运行官方 Linux 版微信，用 AT-SPI（Linux 的无障碍接口）读界面，用 xdotool 和 xclip（模拟键盘鼠标、剪贴板粘贴）操作界面。
不注入代码，不 hook，不改微信的任何文件。

```
 wechat 容器                                    brain 容器
 ┌───────────────────────────────┐   事件     ┌──────────────────────────────────┐
 │ 微信 ← AT-SPI / xdotool →     │ ────────→  │ 该不该回？会话记录、记忆、提醒      │
 │ bot/bridge.py  (:8700)        │ ←────────  │ → 大模型（联网、看图、读文件、工具）│
 │   监听 + 发送 + 取媒体         │  /send     │ brain/app.py (:8800)              │
 └───────────────────────────────┘  /media    │ brain/appapi.py (:8810) ← 手机 APP │
                                              └──────────────────────────────────┘
                                                   ↑ tailscale 容器（tailnet 内）
```

## 目录

| 路径 | 作用 |
| --- | --- |
| `Dockerfile`、`docker/` | 微信镜像：Ubuntu 24.04 + 官方微信 deb + Xvfb/openbox/x11vnc/noVNC + AT-SPI + PulseAudio 虚拟声卡；`docker/start.sh` 是入口 |
| `bot/wxlinux.py` | 底层：读控件、点击 / 按键、剪贴板、取屏幕像素、跨进程界面锁 |
| `bot/wxview.py` | 界面结构：会话列表、当前聊天、输入框、消息列表、登录状态、打开会话 |
| `bot/send.py` | 发文字、图片、语音 |
| `bot/receive.py` | 读消息（方向、类型、群发送者）、取图片 / 文件 / 表情、语音转文字、监听新消息 |
| `bot/contacts.py` | 读微信「通讯录」里的全部好友和保存的群 |
| `bot/bridge.py` | 常驻服务：把事件推给 brain；提供 `/send`、`/media/<名字>`、`/contacts`、`/health` |
| `bot/audio.py` | 虚拟麦克风工具 |
| `brain/app.py` | 回不回、会话记录、调度、提醒到点、定时任务 |
| `brain/llm.py` | 调用大模型：系统提示词，anthropic 格式的请求和联网工具，英文原文改写 |
| `brain/openai_api.py` | openai 格式（`/chat/completions`）的请求：消息格式转换、工具调用的轮次、不能看图时自动降级 |
| `brain/web.py` | openai 格式用的联网：SearXNG 搜索、读网页（不访问内网地址，遵守 robots.txt） |
| `brain/tools.py` | 模型能调用的工具：提醒、定时任务、备忘、记账、清单、记忆、商家目录、当地常用网站（按说话的人限定范围） |
| `brain/memory.py` | 长期记忆：空闲时把新聊天整理成每个人的资料卡和会话摘要 |
| `brain/content.py` | 把图片、PDF、Word、Excel、文本变成模型能读的内容 |
| `brain/settings.py` | 主人名单、绑定验证码、回复范围、权限 |
| `brain/appapi.py` | 手机 APP 的 JSON 接口，也提供网页版 |
| `brain/web/` | iPhone / 浏览器用的网页版（原生 JS，不用构建）；`brain/web-custom/` 里的同名文件优先 |
| `brain/db.py`、`brain/store.py` | SQLite（提醒、备忘、记忆、设置）和按会话存的聊天记录 |
| `brain/humanize.py` | 回复节奏、全局限频、夜间不回 |
| `brain/everyday.py` | 记账、清单、计算器、日期和农历、看聊天记录 |
| `brain/lunar.py` | 农历（1901–2099）：公历农历互转、节日 |
| `brain/shopping.py` | 各个国家和地区的购物、比价和生活常用网站，商家目录 |
| `brain/voice.py`、`brain/contacts.py` | 语音合成（两种接口格式）、通讯录缓存 |
| `brain/VERSION`、`brain/version.py` | 版本号，后台、网页版和安卓 APP 共用 |
| `android/` | 安卓 APP（Kotlin + Jetpack Compose），在 Docker 里编译 |
| `nas/` | 不能构建镜像的 NAS 用的模板和打包脚本，也用来搬家 |
| `scripts/` | `setup`（生成 `.env`）、`bind-owner`（不用 APP 添加主人）、`web-link`（网页版登录链接） |
| `tests/` | 离线测试和日常场景测试 |

## 收消息是怎么做的

AT-SPI 里的消息只有文字，没有“谁发的”，所以：

1. 发现新消息：盯着会话列表里每一行的预览和未读数，哪一行变了就去读哪个会话。当前打开的会话还会直接盯着消息列表。
2. 分清是谁说的：从屏幕上取像素，看头像在哪一边。左边是别人，右边是自己，两边都没有就是时间或者系统提示。
3. 群里是谁发的：单击对方的头像，读弹出来的资料卡（只留名字和微信号），再按 Esc 关掉。按头像的像素缓存，同一个人只点一次。
   千万不能双击头像，双击是“拍一拍”。
4. 补齐漏掉的：消息列表里只有屏幕上看得到的几条，一次来很多条时要往上翻页。滚轮每两格之间要隔 200 毫秒以上，太快会被加速。
5. 图片、文件和语音：右键消息。图片选「复制」，剪贴板里就是原图；文件选「复制」，剪贴板里是本地路径；语音选「语音转文字」。
   表情没有「复制」，只能从屏幕上截下来。

打开会话读消息，手机上这个会话也会变成已读。

## 已确认的界面结构（微信 4.1.13.29）

| 元素 | 角色 / 名称 | 备注 |
| --- | --- | --- |
| 会话列表 | `list '会话'` → `list item` | 名字按行：会话名、未读 `[2条]`、标记 `[有人@我]`、预览、时间 |
| 当前聊天标题 | 聊天区顶部 `label` | 群聊带人数，如 `家人群(3)` |
| 输入框 | `text`，名字是聊天名 | 有 Text 接口，能读草稿 |
| 发送 / 发语音 | `push button '发送'`、`'发语音'` | 输入框为空时「发送」不可用 |
| 消息列表 | `list '消息'` → `list item` | 没有发送者 / 方向信息；只包含可见的行 |
| 消息名字 | 文字原文；`图片`；`语音3"秒…`；`文件\n<文件名>\n44.4K`；`动画表情`；时间分隔 `14:50` | 群里气泡上方的发送者名字读不到 |
| 资料卡 | 单击头像弹出的顶层 `filler` | `label '微信号：'` 后面跟值 |
| 通讯录 | `list '通讯录'` → 分组标题（`联系人5`）、字母、联系人 | 只包含可见的行，要翻页 |
| 登录界面 | `push button '二维码'` 或 `push button '登录'` | 点「登录」后需在手机上确认 |

调试命令：

```powershell
docker exec wechat-bot python3 /opt/bot/atspi_dump.py --visible --depth 25     # 控件树
docker exec wechat-bot python3 /opt/bot/receive.py sessions                     # 会话列表
docker exec wechat-bot python3 /opt/bot/receive.py read --chat 文件传输助手       # 读一个会话
docker exec wechat-bot python3 /opt/bot/send.py --chat 文件传输助手 --text "测试"  # 预检；加 --confirm 才真的发
docker exec wechat-bot python3 /opt/bot/contacts.py                             # 读通讯录
docker exec wechat-bot python3 /opt/bot/audio.py test                           # 测试虚拟麦克风
```

## 注意事项

- 同一个微信号的电脑端同时只能登录一个：容器里登录后，别的电脑上的微信会被挤下线。
- 微信版本：构建时下载腾讯官方的最新版，`docker-compose.yml` 里的 `WECHAT_DEB_SHA256` 锁定了版本；安装包一变构建就失败
  （界面结构可能变了，需要重新适配）。
- openbox 不能配鼠标绑定（`docker/openbox-rc.xml` 里 `<mouse>` 必须留空），否则微信收不到任何点击。
- `xdotool mousemove --sync` 在鼠标已经停在目标位置时会一直等，所以不用 `--sync`。

## 测试

离线测试不花钱：不调用大模型，不碰微信，用临时数据库。测的是重复规则和夏令时、权限隔离、主人绑定和防猜、
手机接口的鉴权和坏请求、路径穿越、收到消息后回不回、每日次数、出错提示、压缩炸弹、两种接口格式的转换、读网页时拦内网地址、
语音请求的格式、APP 调用的接口是否都存在：

```powershell
powershell -ExecutionPolicy Bypass -File tests\run-offline.ps1       # Linux/macOS: sh tests/run-offline.sh
```

日常场景测试用真的大模型、假的微信，会花一点 API 费用。大约 80 多个场景，里面有一组“坏人”测试
（冒充主人、提示词注入、套隐私、刷屏）。用的是 `.env` 里配置的大模型。天气问题默认问上海，可以用 `SIM_CITY` 和 `SIM_CITY_EN` 改：

```powershell
powershell -ExecutionPolicy Bypass -File tests\run-sim.ps1            # Linux/macOS: sh tests/run-sim.sh
```

改了 `brain/` 之后，两种测试最好都跑一遍。

## 版本号

整个项目只有一个版本号，写在 `brain/VERSION`（比如 `1.0.0`）。后台启动时会在日志里打出来，`/api/status` 里也有；`android/build.*` 编译时读它当 APP 的版本号（versionCode 按 1.2.3 → 10203 算，只会变大）。放在 `brain/` 里，是因为更新 NAS 时只换 brain 文件夹，版本号能跟着一起过去。

发新版本：

1. 改 `brain/VERSION`。修 bug 加第三位，加功能加第二位，改动大到旧设置不能直接用时加第一位。
2. 在 `CHANGELOG.md`（中文）和 `CHANGELOG.en.md`（英文）最上面写这一版改了什么。
3. 提交后打标签：`git tag v1.0.1`，再 `git push --tags`。
4. 编译给大家下载的 APK：`powershell -ExecutionPolicy Bypass -File android\build.ps1 -Public`（Linux / macOS：`sh android/build.sh --public`），
   在 GitHub 上给这个标签建一个 Release，把生成的 `wechat-bot-<版本号>.apk` 传上去。
   第一次会在 `android/signing/` 生成签名密钥，一定要备份：以后每个版本都要用它签名，大家才能直接覆盖安装。

不加 `-Public` 编译的 APK 会把 `.env` 里的服务器地址和 `APP_TOKEN` 写进去，装好就能连上，适合只给自己用。

## 贡献

欢迎提 issue 和 PR。提交前请跑一下离线测试。`.env`、`nas-bundle/`、APK、`android/custom/`、`brain/web-custom/` 不要提交（`.gitignore` 已经排除了）。
加了新的设置项，记得同时改 `.env.example` 和两份 `docs/*/configuration.md`。
