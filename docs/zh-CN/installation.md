# 部署

中文 · [English](../en/installation.md)

部署一共三步，第二步按你的机器**挑一种**做就行，另外两种不用看：

1. [准备设置文件](#第一步-准备设置文件)：下载代码，生成并填好 `.env`
2. [启动](#第二步-启动三选一)：三种方式选一种
3. [登录微信、设主人](#第三步-登录微信设主人)

第二步怎么选：

| 你的机器 | 用哪种 |
| --- | --- |
| Linux 服务器、能 SSH 登录的 NAS、装了 Docker Desktop 的电脑 | [方式一：命令行](#方式一-命令行) |
| 只能在网页里管理的 NAS（群晖、极空间、绿联、飞牛、威联通……），Docker 能构建镜像 | [方式二：NAS 的 Docker 页面](#方式二-nas-的-docker-页面) |
| NAS 的 Docker 不能构建镜像 | [方式三：电脑上构建，NAS 上导入](#方式三-电脑上构建nas-上导入) |

「构建镜像」就是 Docker 按项目里的说明，自己把微信和机器人程序装好。不确定你的 NAS 能不能做，先试方式二，报错了再换方式三。

装好以后怎么更新、停止、搬到别的机器，看最后的 [以后用得上](#以后用得上)。

## 开始之前

- 一台 x86_64 的机器，装好 Docker（带 Compose），内存 4 GB 以上，微信自己就要占 1 GB 多。
  目前只在 x86_64 上测试过。ARM 的机器（树莓派、苹果 M 系列芯片的 Mac、ARM 处理器的 NAS）还没测过，镜像里装的也是 x86_64 版的微信，暂时用不了。
  想让机器人一直在线，就放在一台不关机的机器上。
- 一个微信号，最好是小号。登录后，这个号在别的电脑上的微信会被挤下线。
- 一个大模型的 API key，还有它的接口地址和模型名（看服务商的文档）。
- 想在手机上管理，或者机器人不在你身边，再准备一个 [Tailscale](https://tailscale.com) 账号（个人免费），
  见 [手机 APP](phone-app.md)。

第一次构建要下载 1 GB 多，整个过程大概半小时。

---

## 第一步 准备设置文件

在哪台机器上做：

- 用方式一的，就在跑机器人的那台机器上做。
- 用方式二、方式三的，在你自己的电脑上做，弄好后再把整个文件夹传到 NAS 上。NAS 的网页里没法运行脚本。

### 1. 拿到代码

```sh
git clone https://github.com/Eonence/wechat-bot.git
cd wechat-bot
```

没装 git 的话，在 GitHub 页面点 Code → Download ZIP，解压后在解压出来的文件夹里操作。

### 2. 生成 .env

```sh
sh scripts/setup.sh                                          # Linux / macOS
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # Windows
```

它会把 `.env.example` 复制成 `.env`，顺便生成几个随机值：机器人和后台之间的口令、手机访问口令、远程画面的密码，
还有一个固定的“设备身份”（主机名和 MAC 地址，微信靠它认出是同一台电脑）。再运行一次也不会覆盖已经有的值。

### 3. 填 .env

用文本编辑器打开 `.env`，至少改这几行：

```ini
LLM_API_FORMAT=openai             # 或 anthropic
LLM_BASE_URL=https://...          # 服务商给的接口地址，一般以 /v1 结尾
LLM_API_KEY=...
LLM_MODEL=...                     # 服务商文档里的模型名
BOT_TZ=Asia/Shanghai              # 你的时区，提醒按它算
BOT_PRIVATE_CHATS=张三,李四        # 在哪些私聊里回复，* 表示所有私聊（以后可以在手机上改）
BOT_GROUPS=家人群                  # 在哪些群里被 @ 时回复，* 表示所有群
```

用 openai 格式又想让它能联网搜索，把这两行前面的 `#` 去掉，会顺带启动一个私有的搜索服务（SearXNG）：

```ini
COMPOSE_PROFILES=search
SEARCH_URL=http://search:8080
```

其他设置（语音、防封、说话风格……）见 [配置](configuration.md)。`.env` 里有密钥，别上传到网上，也别发给别人。

---

## 第二步 启动（三选一）

### 方式一 命令行

适合 Linux 服务器、能 SSH 的 NAS、装了 Docker Desktop 的电脑。在项目文件夹里运行：

```sh
docker compose up -d --build
```

第一次要构建两个镜像，等十几分钟，之后再启动只要几秒。看看是不是都跑起来了：

```sh
docker compose ps
docker logs -f wechat-bot-brain
```

日志里出现 `WeChat Bot 1.0.0 listening on :8800` 这样一行就好了（版本号以你下载的为准）。

接着做 [第三步](#第三步-登录微信设主人)。

### 方式二 NAS 的 Docker 页面

NAS 的 Docker 应用只要有「项目」或「Compose」功能，并且能构建镜像，就能直接用项目里的 `docker-compose.yml`。
下面以群晖为例，其他牌子界面不一样，思路相同。

#### 群晖

要求：

- DSM 7.2 或更新。7.2 才有 Container Manager 的「项目」功能，版本号在 控制面板 → 信息中心 → 常规。
- 处理器是 Intel 或 AMD 的（控制面板 → 信息中心 → 常规 →「CPU」），一般是型号带「+」的，比如 DS224+、DS423+、DS923+。
  j 系列、DS223、DS124 这类 ARM 机型暂时用不了（目前只在 x86_64 上测试过）。
- 内存 4 GB 以上比较稳。

步骤：

1. 套件中心搜「Container Manager」，安装。装好后会多出一个共享文件夹 `docker`。
2. 把第一步准备好的整个文件夹传到 NAS 上：Windows 资源管理器的地址栏输入 `\\<NAS的IP>\docker`
   （Mac：访达 → 前往 → 连接服务器 → `smb://<NAS的IP>/docker`），把文件夹复制进去，改名叫 `wechat-bot`。
   `.env` 一定要一起传过去。用 File Station 上传也行。
3. Container Manager → 项目 → 新增：项目名称填 `wechat-bot`，路径选 `docker/wechat-bot`。文件夹里已经有
   `docker-compose.yml`，它会问要不要用现有的文件，选是，内容不用改。网页门户（Web Station）不用设置。
   勾上「项目创建完成后立即启动」，点完成。
4. 第一次会在 NAS 上构建镜像，日志窗口要跑一阵子，最后出现 `Exit Code: 0` 就好了。
   项目 → `wechat-bot` → 容器里能看到 `wechat-bot`、`wechat-bot-brain`、`wechat-bot-tailscale` 在运行。

日志里出现 `Permission denied` 的话，是群晖的文件夹权限挡住了容器里的程序（它们用编号为 1000 的普通用户运行）。
在 控制面板 → 终端机和 SNMP 里临时打开 SSH，用管理员账号登录后运行
`sudo chown -R 1000:1000 /volume1/docker/wechat-bot/bot /volume1/docker/wechat-bot/brain`，再重启项目。用完可以把 SSH 关掉。

#### 极空间、绿联、飞牛、威联通

在 Docker 应用里找「Compose」或「项目」，做法一样：把准备好 `.env` 的整个文件夹传上去，用里面的 `docker-compose.yml` 建项目。

两个常见的坑：

- 有的 NAS 不认 `./bot` 这种相对路径，把 `docker-compose.yml` 里的 `./` 换成文件夹在 NAS 上的完整路径就行。
- 有的不支持构建镜像，那就换 [方式三](#方式三-电脑上构建nas-上导入)。

接着做 [第三步](#第三步-登录微信设主人)。

### 方式三 电脑上构建，NAS 上导入

NAS 自己不能构建镜像时，就在一台装了 Docker 的电脑上构建好、打成一个包，再导入 NAS。用第一步准备文件夹的那台电脑就行。

1. 在项目文件夹里构建镜像：`docker compose build`
2. 打包。路径填这个文件夹将来在 NAS 上的完整路径（群晖一般是 `/volume1/docker/wechat-bot`）：

   ```powershell
   powershell -ExecutionPolicy Bypass -File nas\pack.ps1 -NasPath "/volume1/docker/wechat-bot"
   ```

   Linux / macOS：`sh nas/pack.sh /volume1/docker/wechat-bot`

3. 把 `nas-bundle/wechat-bot/` 里的东西全部传到 NAS 上的那个文件夹，在 Docker 应用里导入 `images/` 下的三个 tar
   （群晖：Container Manager → 映像 → 导入 → 从文件添加）。
4. 用包里的 `docker-compose.yml` 建项目并启动。`wechat-bot-restore` 很快就会停下，这是正常的，它只在第一次启动时准备数据。

接着做 [第三步](#第三步-登录微信设主人)。

---

## 第三步 登录微信、设主人

### 1. 登录微信

机器人的微信在容器里运行，要在浏览器里打开它的远程画面来登录：

- 就在跑机器人的这台电脑上：<http://localhost:6080/vnc.html>
- 局域网里的另一台设备（比如机器人装在 NAS 上）：在 `.env` 里设 `VNC_BIND=0.0.0.0`，重启后打开 `http://<机器的IP>:6080/vnc.html`
- 用了 Tailscale：`https://<TS_HOSTNAME>.<Tailnet DNS name>:8443/vnc.html`，见下面的 [Tailscale 地址怎么查](#tailscale-地址怎么查)

点 Connect，输入 `.env` 里的 `VNC_PASSWORD`，用**机器人那个微信号**的手机扫码登录。

登录状态会一直保存，重建容器也不用重新扫码。不过微信每次重启，都要在机器人的手机上确认一次。
新登录的设备看不到以前的聊天记录，这是微信自己的规定。

#### Tailscale 地址怎么查

地址由两部分组成，比如 `https://wechat-bot.tail1234.ts.net`：

- `wechat-bot`：机器名，就是 `.env` 里的 `TS_HOSTNAME`（默认 `wechat-bot`）。
- `tail1234.ts.net`：你的 Tailnet DNS name。登录 Tailscale 网页后台，打开 DNS 页面（<https://login.tailscale.com/admin/dns>），
  「Tailnet DNS name」那一栏就是它。

远程画面在这个地址后面加 `:8443/vnc.html`；手机 APP 和网页版直接用这个地址。

### 2. 把自己设为主人

主人什么都能用，不受次数限制，能看所有人的提醒。认主人只认微信号，别人改个昵称冒充不了。

- 方式一：在跑机器人的机器上运行 `sh scripts/bind-owner.sh`（Windows：`powershell -ExecutionPolicy Bypass -File scripts\bind-owner.ps1`）。
- 方式二、三：NAS 上没法运行脚本，用手机 APP 或网页版的「设置 → 主人 → 添加主人」。还没装 APP 的话，
  在 `.env` 里设 `APP_BIND=0.0.0.0`，在局域网里打开 `http://<NAS的IP>:8810` 用网页版。

都会给你一个 6 位验证码，10 分钟内有效。用**你自己的**微信私聊机器人，发 `绑定 123456`（换成你的验证码）。

### 3. 试一试

用你自己的微信私聊机器人：「你好，你能做什么」「明天下午三点提醒我交报告」「帮我记一下：车位号是 B2-117」
「今天有什么新闻」。更多用法见 [使用说明](usage.md)。

想在手机上管理提醒和备忘，接着看 [手机 APP](phone-app.md)。

---

## 以后用得上

### 更新

先看看 [更新记录](../../CHANGELOG.md) 这次改了什么。装的是哪个版本，在手机 APP 或网页版的「设置 → 关于」里能看到。

| 你用的方式 | 怎么更新 |
| --- | --- |
| 方式一 | 在项目文件夹里运行 `git pull`，再 `docker compose up -d --build` |
| 方式二 | 用新版本的文件覆盖 NAS 上的文件（`.env` 留着），在项目里 停止 → 构建 → 启动 |
| 方式三 | 在电脑上更新代码，重新 `docker compose build` 和打包，在 NAS 上导入新镜像，再重启项目 |

数据都在 Docker 卷里，更新不会丢。

只改了 `brain/` 文件夹的更新（更新记录里会写），不用重新构建，也不用重启微信：把 `brain` 文件夹换成新的，
重启 `wechat-bot-brain` 这一个容器就行。别的容器不要动，微信一重启就要在手机上重新确认登录。

### 停止、卸载

```sh
docker compose stop              # 停止
docker compose down              # 删掉容器，数据卷还在
docker compose down -v           # 连数据一起删：登录状态、聊天记录、提醒、记忆都没了
```

NAS 上在 Docker 应用的项目里点停止或删除，效果一样。删除项目时一般会问要不要连数据卷一起删。

### 搬到另一台机器

`nas/` 的打包脚本能把一个正在运行的机器人连同数据（微信登录状态、聊天记录、提醒、记忆、Tailscale 身份）整个搬走。
在原来那台机器上运行方式三的打包命令，后面加 `-Data`（`pack.sh` 用 `--data`），它会先停掉这台机器上的机器人，
再把数据一起打进包里。原来那台机器要能运行命令，比如一台电脑或者能 SSH 的服务器。到新机器上按方式三的第 3、4 步导入、启动。

同一个微信号、同一个 `TS_HOSTNAME` 不能在两台机器上同时运行。确认新地方能用了，再把旧的删掉。

遇到问题先看 [常见问题](troubleshooting.md)。
