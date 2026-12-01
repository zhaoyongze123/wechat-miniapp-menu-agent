# Hub 与 Windows Worker 部署指南

一个 Hub 可接入多台 Windows Worker，也可与其中一台 Worker 共用宿主机。程序、业务数据与交付目录独立。生产安装、升级和迁移须获得维护者授权；测试使用独立环境。

## 1. 部署 Hub

准备 Docker Engine（Windows 可使用 Docker Desktop）、Docker Compose 和可信内网访问方式。使用支持 Linux amd64 镜像的宿主环境。

1. 从 [正式 Releases](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases) 选择包含 Hub 镜像的适用版本，按发布清单核验资产身份与 SHA-256，使用 `docker load -i <Hub 镜像归档>` 导入。已有可信 GHCR 镜像可按清单摘要拉取并核验。
2. 复制 [hub/.env.example](hub/.env.example) 为 `deploy/hub/.env`，配置管理员口令、允许访问的 Host、发布版本和实际镜像标签。按需设置 `MENU_CAPTURE_DELIVERY_MOUNT` 为可写宿主机交付目录；默认使用 Compose 同级的 delivery。真实配置见 [compose.yaml](hub/compose.yaml)。
3. 在仓库根目录执行：

```bash
docker compose --env-file deploy/hub/.env -f deploy/hub/compose.yaml up --no-build -d --wait
```

4. 默认访问 `http://127.0.0.1:8766`，管理员账号为 `admin`。检查 `/healthz` 与认证后的 `/api/version`。跨设备访问通过可信内网代理，Hub 默认仅绑定宿主机回环地址；例如 Tailscale 环境可配置 `tailscale serve --bg --tcp=8766 tcp://127.0.0.1:8766`，并将实际内网 Host 加入允许列表。禁止直接暴露公网；涉及不可信网络时必须使用 HTTPS。

保持 Compose 项目、命名数据卷及交付挂载稳定；不要因版本升级创建新卷。交付目录语义见 [成品交付](../docs/delivery/README.md)。

## 2. 安装与接入 Worker

每台 Windows 10/11 x64 采集电脑分别执行：

1. 安装并登录微信，准备可用的交互桌面及访问 Hub 的网络。若需指定业务数据位置，在安装前设置当前用户的 `MENU_CAPTURE_HOME`；默认数据根为 `%LOCALAPPDATA%\MenuCapture`。
2. 从包含 Windows 资产的正式 Release 下载并核验 `Yipu.MenuCapture-win-x64-stable-Setup.exe`，安装后由开始菜单打开工作台（默认 `http://127.0.0.1:8765`）。安装包自带必要运行时；无需额外安装 UiPath 或开发环境。首次运行由启动器登记用户登录启动入口。
3. 在 Hub「采集电脑」生成一次性配对码，在 Worker 设置填写 Hub 地址、设备名称及配对码。全自动采集需配置并测试 GUI Agent 模型服务；在「环境与连接」检查桌面、微信、模型及共享连接。

新增采集电脑重复本节即可，不需要新增 Hub 或数据卷。已配对 Worker 升级不得重新初始化业务数据或设备身份。

## 3. 首次业务验收

- 在 Hub 创建或选择项目，导入、分析、确认并发布二维码素材，分配至少一家门店；Worker 确认已下载且可离线采集，再执行实际采集。
- 核对本机结果、Hub 同步、质量审核及合格成品目录；多设备场景检查分配互斥。按实际部署范围验证登录启动、半自动操作、离线补传和必要恢复流程。
- 日常升级只验证受影响能力，复用已有有效证据。平台、安装与回滚类破坏性实验必须在独立测试机或虚拟机进行。

## 4. 配置 Hub 应用内更新（可选）

Hub 更新由独立宿主机执行器 [hub_updater.py](hub-update/hub_updater.py) 完成，容器不挂载 Docker Socket。未配置执行器时可正常运行 Hub，但不提供应用内安装。

在宿主机独立运维目录部署与当前版本兼容的执行器，使用可长期运行的 Python 环境及有权访问现役 Docker 的账号。运行时环境配置如下（以实际部署值为准）：

| 环境变量 | 配置 |
| --- | --- |
| `HUB_UPDATE_TOKEN` | 独立随机令牌，至少 16 字符，与 Hub 一致 |
| `HUB_UPDATE_COMPOSE_FILE` | 现役 compose.yaml 的绝对路径 |
| `HUB_UPDATE_PROJECT` / `HUB_UPDATE_SERVICE` | 实际 Compose 项目 / 服务，默认 menu-capture / hub |
| `HUB_UPDATE_DATA_VOLUME` | 实际命名业务数据卷，先检查现有容器挂载，不猜测 |
| `HUB_UPDATE_STATE_DIR` | 独立可写状态目录；归档默认位于其 archives 子目录 |
| `HUB_UPDATE_IMAGE_REPO` | 现役本地镜像仓库名，不含版本标签 |
| `HUB_UPDATE_HEALTH_URL` | 宿主机实际 Hub 地址，默认 http://127.0.0.1:8766 |
| `HUB_UPDATE_HEALTH_USER` / `HUB_UPDATE_HEALTH_PASSWORD` | 用于认证版本健康检查的 Hub 管理员凭据 |
| `HUB_UPDATE_BIND` / `HUB_UPDATE_PORT` / `HUB_UPDATE_ALLOWED_CLIENTS` | 容器可达的宿主监听地址、端口（默认 8767）、实际受信 Docker 来源网段 |
| `HUB_UPDATE_REGISTRY_REPO` | 可选固定 GHCR 仓库，启用 OCI 分层更新；需配置有读取权限的 Docker 登录 |
| `HUB_UPDATE_REQUIRE_OCI` | 可选，设为 1 时仅允许 OCI，不回退完整归档 |

执行器启动目录使用现役 Compose 配置目录（包含 .env），或在服务环境中完整提供同一套 Compose 变量。执行器切换时不会传入自定义 --env-file，因此须避免环境变量覆盖实际管理员口令、挂载、端口及连接配置。启动命令为 `python <执行器绝对路径>/hub_updater.py`，通过宿主机既有服务或计划任务管理，不依赖 Worker 的 current 目录。

在 Hub 的 .env 增加 `HUB_UPDATE_URL=http://host.docker.internal:8767`（端口按实际值）和相同的 `HUB_UPDATE_TOKEN`，按原 Compose 配置重建 Hub 容器。宿主机防火墙与来源白名单仅允许实际容器访问；令牌及口令不进入仓库或日志。验证执行器的认证 /status、Hub 更新资格及健康检查；OCI 模式需确认 capabilities.oci（严格模式另确认 oci_only）。未验证环境不得直接安排生产更新。

## 5. 升级、回滚与历史迁移

- 已具备更新资格的 Hub / Worker 使用「设置 → 软件更新」，选择立即更新或空闲后更新；以实际版本、事务终态及健康检查确认成功。
- 保持现役数据根、Compose 项目及数据卷。异常按 [软件更新与恢复契约](../docs/updates/README.md) 处理；禁止强制覆盖 current、手工解除恢复闸门、直接降级或删除业务卷。
- 普通升级不复制整份运行目录、素材、截图或数据卷；必要恢复点按 [工程规范](../docs/governance/engineering-standards.md) 管理。
- 旧 Inno → Velopack 及历史数据转换仅在实际存在旧环境时按 [历史迁移说明](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/blob/6a844aa3fe16b67708bf51c5a681ba7a383af6e3/deploy/README.md#迁移旧-windows-备份) 和 [旧框架迁移说明](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/blob/6a844aa3fe16b67708bf51c5a681ba7a383af6e3/deploy/README.md#升级与回滚) 核验后执行，不作为新机安装步骤。历史命令不能替代现行安全规则。
- 构建、CI、发布与验收统一遵循 [工程规范](../docs/governance/engineering-standards.md)，不在部署文档重复定义。

## Windows 半自动远程控制

可选功能，Worker 仍监听本机回环地址。在独立测试环境配置可信内网 HTTPS 反向代理（如 [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve)），保留请求 Host 并传递可信 HTTPS 协议信息。

在 Worker 运行用户或服务环境设置 `MENU_CAPTURE_REMOTE_CONTROL_HOST` 为代理 HTTPS 域名，`MENU_CAPTURE_REMOTE_CONTROL_PASSWORD` 为独立操作员密码（至少 16 字符），重启后验证。操作员使用 operator 账号访问该域名的 /remote-control；仅开放半自动状态、截图、判退及门店名称相关白名单操作。置顶控制窗依赖浏览器 Document Picture-in-Picture 支持。鉴权及协议见 [API 契约](../docs/architecture/api-contracts.md)。
