# nas/

一般用不到这个文件夹：在 NAS 上直接用项目根目录的 `docker-compose.yml` 建项目就行，NAS 会自己构建镜像。
You usually don't need this folder: create the project from the root `docker-compose.yml`, the NAS builds the images.

用得到的两种情况 / Two cases where it helps:

- NAS 的 Docker 不能构建镜像：在别的电脑上构建好，用 `pack.ps1` / `pack.sh` 打包，再导入 NAS。
  The NAS can't build images: build them elsewhere, pack them with `pack.ps1` / `pack.sh`, import them on the NAS.
- 把已经在跑的机器人连同数据搬到另一台机器（加 `-Data` / `--data`）。
  Move a running bot with its data to another machine (add `-Data` / `--data`).

步骤 / Steps:
- 不能构建镜像 / can't build images: [中文](../docs/zh-CN/installation.md#方式三-电脑上构建nas-上导入) · [English](../docs/en/installation.md#way-3-build-on-a-computer-import-on-the-nas)
- 搬家 / moving: [中文](../docs/zh-CN/installation.md#搬到另一台机器) · [English](../docs/en/installation.md#moving-to-another-machine)
