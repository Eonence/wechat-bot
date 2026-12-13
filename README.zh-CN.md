# WeChat Bot

[English](README.md) · 中文

把一个微信号变成 AI 助手。官方 Linux 版微信跑在 Docker 里，收到消息就交给你配的大模型来回。

它能干的事：

- 聊天、问问题。天气、新闻、汇率、附近的店这类会变的东西，它会自己上网查，最后附上网址
- 看图片，读 PDF、Word、Excel
- 设提醒（农历生日也行），设定时任务，比如每天早上把天气发给你
- 记备忘、记账，一家人在群里共用一张购物清单
- 总结群里聊了什么，记住每个人的事
- 你想听的时候，用语音回

手机上能管提醒、备忘、聊天记录和权限。安卓有 APP，iPhone 用网页版。

先说风险：自动操作微信违反腾讯的服务条款，账号有可能被限制。

## 用途限制

- 只供个人学习和自用。
- 禁止商业用途。
- 禁止用于营销、群控、骚扰。
- 账号被限制、被封，以及由此带来的法律责任，都由使用者自己承担。

## 原理

```
 wechat 容器                                   brain 容器
 ┌──────────────────────────────┐   新消息    ┌────────────────────────────────┐
 │ 官方 Linux 版微信             │ ────────→  │ 判断回不回、聊天记录、记忆、提醒 │
 │ 用无障碍接口（AT-SPI）读界面  │ ←────────  │ 调用大模型生成回复               │
 │ 用 xdotool 模拟键盘鼠标       │   要发的话  │                                │
 └──────────────────────────────┘            └────────────────────────────────┘
                                                  ↑ 手机经 Tailscale 连进来
```

没有注入代码，也没改微信的文件。它就是读屏幕上的界面，再模拟键盘鼠标去点、去打字。

## 大模型

支持两种接口格式：

- `openai` 格式（`/chat/completions`）：大部分大模型服务都有，本地跑的模型也大多兼容。
- `anthropic` 格式（`/v1/messages`）。

在 `.env` 里填接口地址、API key 和模型名。模型得支持工具调用（function calling），不然设不了提醒和备忘；
想让它看图，就要用能看图的模型。详见 [配置](docs/zh-CN/configuration.md#大模型)。

## 快速开始

要一台能跑 Docker 的 x86_64 机器（Linux 服务器、NAS、装了 Docker Desktop 的电脑都行，内存 4 GB 以上），
一个微信小号，还有一个大模型的 API key。

```sh
git clone https://github.com/Eonence/wechat-bot.git
cd wechat-bot
sh scripts/setup.sh          # Windows：powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# 打开 .env，填 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL，再看看 BOT_TZ
docker compose up -d --build
```

跑起来以后打开微信的远程画面，用机器人那个号的手机扫码登录。群晖这种只有网页界面的 NAS 也能装，
完整步骤见 [部署](docs/zh-CN/installation.md)。

## 文档

- [部署](docs/zh-CN/installation.md)：服务器、NAS（有群晖的详细步骤）、电脑
- [配置](docs/zh-CN/configuration.md)：大模型、语音、回复谁、权限、说话风格
- [使用说明](docs/zh-CN/usage.md)：都能让它干什么
- [手机 APP](docs/zh-CN/phone-app.md)：安卓 APP 和 iPhone 网页版
- [安全与隐私](docs/zh-CN/security.md)：数据存在哪、发给了谁，谁能连进来
- [开发](docs/zh-CN/development.md)：内部原理、测试、参与开发
- [常见问题](docs/zh-CN/troubleshooting.md)
- [更新记录](CHANGELOG.zh-CN.md)：每个版本改了什么

## 费用

大模型按你用的那家收费，平时聊天用个小点的模型就够了。
语音可以用 [breezeblue.ai](https://breezeblue.ai)，每天签到能领积分，自己用基本够。

## 许可证

[MIT](LICENSE)，外加上面的用途限制（写在 LICENSE 末尾）。
微信本身是构建镜像时从腾讯官网下载的，不在这个仓库里。
