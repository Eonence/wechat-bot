# 配置

中文 · [English](../en/configuration.md)

设置分两处：

- `.env`：大模型、口令、语音这些启动时就要定下来的。改完运行 `docker compose up -d`，改过的容器会重新创建。
- 手机 APP 或网页版的「设置」页：回复谁、谁是主人、其他人能用什么，改了马上生效。
  `.env` 里的 `BOT_PRIVATE_CHATS`、`BOT_GROUPS` 只在第一次启动时用一下，之后以手机上的为准。

## 大模型

| 变量 | 说明 |
| --- | --- |
| `LLM_API_FORMAT` | `openai` 或 `anthropic`，默认 `openai` |
| `LLM_BASE_URL` | 接口地址，照服务商文档填。openai 格式一般以 `/v1` 结尾，程序会在后面加 `/chat/completions`。anthropic 格式可以不填 |
| `LLM_API_KEY` | API key |
| `LLM_MODEL` | 模型名 |
| `LLM_PROXY` | 访问接口要走 HTTP 代理时填。代理就在跑 Docker 的那台电脑上的话，写 `http://host.docker.internal:端口` |

对模型的要求：

- 得支持工具调用（function calling）。提醒、备忘、记忆都靠工具，不支持的模型只能陪你聊天。
- 能看图的模型才看得了图片。不能看图的，程序会告诉它“这里有张图片，你看不到”。
- 本地模型（Ollama、vLLM 之类）只要有 openai 格式的接口就能用，地址填 `http://host.docker.internal:端口/v1`。

联网搜索：

- anthropic 格式的接口自带搜索和读网页，在服务商那边跑，按次另外收钱。
- openai 格式由程序自己读网页，搜索得靠 [SearXNG](https://docs.searxng.org/)。在 `.env` 里加上
  `COMPOSE_PROFILES=search` 和 `SEARCH_URL=http://search:8080`，`docker compose up -d` 时会顺便起一个只给机器人用的
  SearXNG。你自己已经有 SearXNG 的话，`SEARCH_URL` 填它的地址就行（记得在它的设置里打开 json 格式）。
  不配搜索也能用，只是问到最新的消息它会说查不了。

其他和模型有关的：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `BOT_LLM` | 空 | 设成 `mock` 就不调用大模型，只回一句「（模拟回复）收到：…」，用来测收发消息 |
| `BOT_EFFORT` | `medium` | 只对 anthropic 格式有用：推理强度，`low`、`medium`、`high`、`xhigh`、`max`，越高越慢越贵 |
| `BOT_TOOL_EFFORT` | `medium` | 同上，处理提醒、备忘、定时任务时用的推理强度 |
| `BOT_WEB_TOOLS` | 自动 | 同上，`basic` 或 `dynamic`，用哪个版本的搜索工具。小模型默认 `basic`，快也省钱 |

## 机器人

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `BOT_TZ` | `Asia/Shanghai` | 时区，写成「地区/城市」（`Asia/Shanghai`、`Europe/London`、`America/New_York`……）。提醒、“今天”“明天”都按它算，夏令时也会自己处理 |
| `BOT_NAME` | 空 | 机器人叫什么 |
| `BOT_CURRENCY` | 按时区 | 记账时没说币种就用它，比如 `CNY`。不填就按 `BOT_TZ` 猜（上海就是人民币） |
| `BOT_PERSONA_FILE` | `personas/default.txt` | 说话风格文件，路径相对于 `brain/`。写成 `BOT_PERSONA_FILE=`（后面什么都不写）就是普通的助手语气 |
| `BOT_PERSONA` | 空 | 在说话风格后面再补一句要求 |
| `BOT_OWNER_CHAT` | `文件传输助手` | 机器人这个号自己的会话。在机器人的手机上往这里发消息，就算主人在跟它说话。不填 = 关掉 |
| `BOT_PRIVATE_CHATS` | 空 | 一开始回复哪些私聊，逗号隔开，名字和微信里显示的一样；`*` = 所有私聊 |
| `BOT_GROUPS` | 空 | 一开始回复哪些群，群里要 @ 它才回；`*` = 所有群 |
| `WX_WATCH_CHATS` | 空 | 除了回复名单里的会话，还要读哪些会话（只存下来当上下文，不回复），逗号隔开。回复名单是「全部」（`*`）时，所有会话都会读。被读过的会话在手机上会变成已读 |
| `BOT_HISTORY` | `40` | 每次回复带上最近多少条消息 |
| `BOT_DEBOUNCE` / `BOT_MEDIA_DEBOUNCE` | `2.0` / `8.0` | 对方连着发好几条时，等几秒再一起回。最后一条是图片或文件的话多等一会儿，后面一般还有话 |

## 说话风格

默认风格在 `brain/personas/default.txt`：活泼，爱开玩笑；对方难过或者遇到麻烦时会认真关心，说正事也不含糊。
语音默认的语气也是配着它的，俏皮轻快。

想换个风格，照着 `brain/personas/example.txt` 写一个文本文件放进 `brain/personas/`，在 `.env` 里设
`BOT_PERSONA_FILE=personas/<文件名>`，再重启 `wechat-bot-brain`。

## 设备身份和口令

这几个由 `scripts/setup` 自动生成，一般不用管。

| 变量 | 说明 |
| --- | --- |
| `WX_HOSTNAME` / `WX_MAC` | 微信容器的主机名和 MAC 地址。微信靠它们认是不是同一台电脑，搬家时要一起带走 |
| `BRIDGE_TOKEN` | 微信那一侧和后台之间的口令 |
| `APP_TOKEN` | 手机 APP 和网页版的访问口令 |
| `VNC_PASSWORD` | 远程看微信画面的密码，最多 8 位 |

## 手机和远程访问

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `TS_HOSTNAME` | `wechat-bot` | 机器人在 Tailscale 里的机器名，手机连 `https://<TS_HOSTNAME>.<Tailnet DNS name>`（[怎么查](installation.md#tailscale-地址怎么查)） |
| `TS_AUTHKEY` | 空 | 第一次登录 Tailscale 用的 auth key。不填就去 `docker logs wechat-bot-tailscale` 里找登录链接 |
| `VNC_BIND` | `127.0.0.1` | 远程画面（6080 端口）开给谁。`0.0.0.0` = 局域网里都能打开（要密码） |
| `APP_BIND` | `127.0.0.1` | 手机接口和网页版（8810 端口）开给谁。`0.0.0.0` = 局域网里都能打开（要口令） |
| `APP_ID` | `com.wechatbot.app` | 安卓 APP 的包名，想同时装两个版本就改它 |

## 防封

这些只能降低风险，保证不了。

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `BOT_HUMANIZE` | `1` | 按字数模拟看消息、打字要花的时间再回，最少两秒多。`0` = 马上回 |
| `BOT_QUIET_HOURS` | 空 | 这段时间不回别人，比如 `00:30-07:30`，到点了再慢慢回。主人和提醒不受影响 |
| `BOT_MAX_PER_MIN` / `_HOUR` / `_DAY` | `8` / `80` / `400` | 整个号的发送上限（回复加提醒）。超了就往后排，排了 5 分钟以上的回复就不发了 |
| `WX_OPEN_DELAY` | `0.8-2.5` | 看到新消息后，随机等几秒再点开会话 |

## 长期记忆和通讯录

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `BOT_MEMORY_IDLE` | `600` | 一个会话安静多少秒后，把新聊的内容整理进长期记忆 |
| `BOT_CONTACTS_SYNC_HOURS` | `12` | 多久重新读一次微信通讯录（手机上选人时用）。`0` = 只在手机上点同步时才读 |

## 语音回复（可选）

接口地址、key、音色三个都填了才会开。

拿 [breezeblue.ai](https://breezeblue.ai) 举个例子，每天签到能领积分，自己用基本够了：

1. 注册登录，在开发者控制台里建一个 API key。
2. 去音色库挑一个喜欢的声音，记下它的 voice_id。
3. `.env` 里填上（`.env.example` 里已经写好了前两行）：

   ```ini
   TTS_FORMAT=text-to-speech
   TTS_API_URL=https://api.breeze.blue/v1
   TTS_API_KEY=你的 key
   TTS_VOICE=音色的 voice_id
   ```

4. 运行 `docker compose up -d`。

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `TTS_FORMAT` | `speech` | 接口格式，见下面 |
| `TTS_API_URL` | 空 | 接口地址，比如 `https://.../v1` |
| `TTS_API_KEY` | 空 | API key |
| `TTS_VOICE` | 空 | 音色，填服务商给的音色名或 id |
| `TTS_MODEL` | 空 | 模型名，服务商要求时才填 |
| `TTS_PROXY` | 空 | 要走代理时填 |
| `BOT_VOICE_INSTRUCTIONS` | 俏皮轻快的语气 | 告诉语音模型用什么语气说，不支持的服务会忽略 |
| `BOT_VOICE_DAILY_CHARS` | `2000` | 每天最多念多少字，超了就改发文字 |
| `BOT_VOICE_MIRROR` | `0` | `1` = 别人发语音过来，它也用语音回 |

用别家的服务，按它的文档选格式：

- `speech`：`POST <地址>/audio/speech`，请求头 `Authorization: Bearer <key>`，内容里有 `model`、`voice`、`input`。
- `text-to-speech`：`POST <地址>/text-to-speech/<音色>`，请求头 `xi-api-key: <key>`，内容里有 `text`。

两种都要返回 mp3。平时只有对方明确说要语音（「发语音」「说给我听」）它才用语音回。别拿别人的声音去克隆。

## 只在构建时用

| 变量 | 说明 |
| --- | --- |
| `PIP_INDEX_URL` | 构建后台镜像时用的 pip 镜像，比如 `https://pypi.tuna.tsinghua.edu.cn/simple` |

## 回复规则

- 私聊：主人发的都回；别人要在回复名单里（或者名单是 `*`）。
- 群聊：有人 @ 机器人，并且是主人在 @，或者这个群在回复名单里。
- 主人会话：在机器人自己的手机上往 `BOT_OWNER_CHAT`（文件传输助手）发消息。

群里的回复开头会带「@名字 」，不过这只是文字，对方收不到真正的 @ 提醒。
同一个会话连着发好几条只回一次；每个会话每分钟最多回 6 条；机器人自己发的消息不会让它再回。
机器人读的会话里，所有消息都会存下来当上下文，不只是它要回的那条。

## 主人

- 只认微信号（资料卡上的「微信号」），不认昵称和备注。可以有好几个主人。
- 添加：运行 `scripts/bind-owner.sh`（Windows 上是 `scripts\bind-owner.ps1`），或者在手机上点「设置 → 主人 → 添加主人」，
  拿到 6 位验证码后，用要当主人的那个微信私聊机器人，发 `绑定 123456`。验证码 10 分钟内有效，输错 5 次就作废。
- 主人什么都能用，不限次数，所有人的提醒都能看、能改。
- 有好几个主人时，可以在「设置 → 主人」里点「设为管理员」选一个。系统通知（比如提醒或定时任务发不出去）只发给管理员；
  没选的话就是第一个主人。管理员还没私聊过机器人时，通知先发到「文件传输助手」。

## 其他人能用什么

在手机上「设置 → 其他人能用什么」里改：

| 项 | 默认 | 说明 |
| --- | --- | --- |
| 每人每天最多回复 | 10 | 用完了回一句「今天次数用完啦」，当天只说一次。0 = 不限 |
| 联网查资料 | 开 | 搜索、读网页 |
| 发语音 | 开 | 用的是每天的语音额度 |
| 设提醒 | 关 | 打开后只能管自己的提醒 |
| 记备忘 | 关 | 也包括记账和清单 |
| 定时任务 | 关 | 每次执行都要调用一次大模型 |
