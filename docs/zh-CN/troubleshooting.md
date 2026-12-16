# 常见问题

中文 · [English](../en/troubleshooting.md)

大部分问题看日志就知道原因：

```sh
docker compose ps
docker logs --tail 50 wechat-bot-brain
docker exec wechat-bot tail -n 50 /home/wechat/logs/bridge.log
```

## 启动

**`docker compose up` 提示 “run scripts/setup first”**
还没生成设备身份和口令，先运行 `scripts/setup.sh`（Windows 是 `scripts\setup.ps1`）。

**构建失败，说 WECHAT_DEB_SHA256 不对**
腾讯更新了 Linux 版微信。新版的界面可能变了，要重新适配。可以先去 issue 里看看有没有人处理过。

**构建时下载很慢或失败**
国内网络拉 Docker Hub 的镜像、下载 Python 包可能很慢。给 Docker 配一个镜像加速，`.env` 里的 `PIP_INDEX_URL` 填一个 pip 镜像。

**机器是 ARM 的（树莓派、苹果 M 系列 Mac、ARM 的 NAS）**
目前只在 x86_64 上测试过，镜像里装的也是 x86_64 版的微信，ARM 的机器暂时跑不了。

## 微信

**远程画面打不开**
本机是 <http://localhost:6080/vnc.html>，只有跑 Docker 的那台机器能打开。别的设备要么用 Tailscale 的
`https://<TS_HOSTNAME>.<Tailnet DNS name>:8443/vnc.html`（[这个地址怎么查](installation.md#tailscale-地址怎么查)），
要么在 `.env` 里设 `VNC_BIND=0.0.0.0` 后打开 `http://<机器的IP>:6080/vnc.html`。

**点了「登录」，手机一直收不到确认**
在远程画面里点「取消」，它会换成二维码，用机器人的手机微信「扫一扫」扫码登录。

**每次重启都要在手机上确认登录**
微信客户端本来就这样，和设备信息无关。尽量少重启 `wechat-bot` 这个容器。

**突然要重新扫码，像是换了一台电脑**
`WX_HOSTNAME` 或 `WX_MAC` 被改了，或者 `wechat-home` 卷被删了。搬家时这两个值和卷里的数据都要带上。

**被微信限制了**
只能降低风险：用小号，少发消息，打开 `BOT_QUIET_HOURS`，调低 `BOT_MAX_PER_*`，别让它在很多群里说话。

## 回复

**收到了消息但不回**
- 在 brain 的日志里找那条消息，行尾没有 `| reply` 的，说明不在回复范围里（私聊名单、群名单，群里要 @）。
- 有 `daily limit`：那个人今天的次数用完了。
- 有 `model error`：后面会写原因。常见的是 API key 不对、余额不够、模型名或接口地址写错、网络不通（需要代理就设 `LLM_PROXY`）。

**完全没收到消息**
- 那个会话不在手机上设的回复名单里，也不在 `WX_WATCH_CHATS` 里。回复范围不是「全部」时，名单外的会话机器人不会去读。
- bridge 日志里的状态不是 `main`，说明微信没登录或者被锁住了。

**说设好了提醒，其实没设**
模型可能不支持工具调用。换一个支持 function calling 的模型。

**看不了图片**
模型不能看图。换一个能看图的模型。

**问最新的消息时说查不了**
openai 格式要配搜索：`.env` 里加 `COMPOSE_PROFILES=search` 和 `SEARCH_URL=http://search:8080`，再 `docker compose up -d`。

**回复慢**
回复前有一段模拟打字的等待（`BOT_HUMANIZE=1`），联网搜索也要几秒。想快一点：`BOT_HUMANIZE=0`，或者换个快一点的模型。

**回复说“这会儿有点卡”**
大模型接口出错了（过载、网络、余额）。同一个会话 10 分钟内只会提示一次，具体错误看 brain 的日志。

## 手机

**显示连不上**
- 手机上的 Tailscale 开着吗？`wechat-bot-tailscale` 容器在跑吗？
- 没填 `TS_AUTHKEY` 的话，看 `docker logs wechat-bot-tailscale` 里有没有登录链接要批准。
- APP 里的地址对不对？在「设置 → 手动修改连接」里看一下，地址要以 `https://` 开头。

**新版 APK 装不上，说签名冲突**
手机上装的旧 APP 签名和新的不一样（比如以前是自己编译的）。先卸载旧的再装，然后重新填一次地址和口令。

**说口令不对**
`.env` 里的 `APP_TOKEN` 改过了。APP 在「设置 → 手动修改连接」里填新口令，网页版用新链接重新登录一次就行。

## 语音

**不发语音**
`TTS_API_URL`、`TTS_API_KEY`、`TTS_VOICE` 三个都要填。对方不是主人的话，再看看手机上「发语音」权限是不是开着。超了每天的额度也会改发文字。
brain 日志里有合成失败的具体原因。`docker exec wechat-bot python3 /opt/bot/audio.py test` 可以测试虚拟麦克风。

## 数据

**备份**：备份 Docker 卷 `wechat-home`、`brain-data`、`tailscale-state`，还有 `.env`。用 `nas/` 打包部署的，备份 `data/` 文件夹和那三个 `.env`。

**从头再来**：`docker compose down -v` 会删掉所有数据，包括微信的登录状态，想清楚再用。
