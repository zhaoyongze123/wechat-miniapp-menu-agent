<p align="center">
  <img src="app/web-react/public/favicon.svg" width="72" height="72" alt="Menu Capture Workbench" />
</p>

# 菜单智能采集工作台 · Menu Capture Workbench

面向餐饮门店的微信小程序菜单采集与交付系统。共享工作台（Hub）集中管理项目、素材、设备、任务和审核；Windows 采集端（Worker）在已登录微信的桌面上执行采集。支持全自动与半自动流程，并保留从二维码素材到菜单截图的业务记录。

**React 19 · TypeScript · Python 3.12 · FastAPI · GUI Agent · Windows · Docker Compose**

[下载 Windows 采集端](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/latest/download/Yipu.MenuCapture-win-x64-stable-Setup.exe) · [最新 Release](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/latest) · [功能概览](#功能概览) · [系统架构](#系统架构) · [技术栈](#技术栈) · [开发](#开发)

> Windows 安装程序、Hub 镜像和更新清单统一在 [Releases](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases) 提供。首页下载链接指向最新正式 Release；若该版本仅发布 Hub，请在 Releases 中选择最近提供 Windows Setup 的正式版本。发布范围与变更见对应 Release 和 [CHANGELOG](CHANGELOG.md)，设备实际运行版本以工作台或 `/api/version` 为准。

## 产品预览

<p align="center">
  <a href="docs/images/readme/hub-workbench.png"><img src="docs/images/readme/hub-workbench.png" alt="共享工作台采集任务总览" width="100%" /></a>
</p>
<p align="center"><strong>共享工作台：采集任务总览</strong></p>

截图来自使用手册，保留原图内容并统一为白底；界面数据为拍摄时状态。

<details open>
<summary>项目、素材与设备</summary>

| <a href="docs/images/readme/project-management.png"><img src="docs/images/readme/project-management.png" alt="项目管理" width="100%" /></a><br/><strong>项目管理</strong> | <a href="docs/images/readme/materials-analysis.png"><img src="docs/images/readme/materials-analysis.png" alt="素材分析与门店清单" width="100%" /></a><br/><strong>素材分析与门店清单</strong> |
| --- | --- |
| <a href="docs/images/readme/material-publish.png"><img src="docs/images/readme/material-publish.png" alt="素材版本发布" width="100%" /></a><br/><strong>素材版本发布</strong> | <a href="docs/images/readme/device-pairing.png"><img src="docs/images/readme/device-pairing.png" alt="采集电脑配对" width="100%" /></a><br/><strong>采集电脑配对</strong> |

</details>

<details>
<summary>采集执行与任务追踪</summary>

| <a href="docs/images/readme/worker-workbench.png"><img src="docs/images/readme/worker-workbench.png" alt="采集端工作台" width="100%" /></a><br/><strong>采集端工作台</strong> | <a href="docs/images/readme/capture-start.png"><img src="docs/images/readme/capture-start.png" alt="开跑采集与模式选择，半自动模式已选中" width="100%" /></a><br/><strong>开跑采集与模式选择（半自动）</strong> |
| --- | --- |
| <a href="docs/images/readme/semi-auto-capture.png"><img src="docs/images/readme/semi-auto-capture.png" alt="半自动采集操作面板" width="100%" /></a><br/><strong>半自动采集操作面板</strong> | <a href="docs/images/readme/task-center.png"><img src="docs/images/readme/task-center.png" alt="任务中心与采集历史" width="100%" /></a><br/><strong>任务中心与采集历史</strong> |

</details>

<details>
<summary>审核、交付与维护</summary>

| <a href="docs/images/readme/quality-review.png"><img src="docs/images/readme/quality-review.png" alt="合格清单与截图张数排序" width="100%" /></a><br/><strong>合格清单与截图张数排序</strong> | <a href="docs/images/readme/delivery-directory.png"><img src="docs/images/readme/delivery-directory.png" alt="合格成品目录与同步状态" width="100%" /></a><br/><strong>合格成品目录与同步状态</strong> |
| --- | --- |
| <a href="docs/images/readme/browser-notifications.png"><img src="docs/images/readme/browser-notifications.png" alt="浏览器通知与提醒" width="100%" /></a><br/><strong>浏览器通知与提醒</strong> | <a href="docs/images/readme/software-updates.png"><img src="docs/images/readme/software-updates.png" alt="软件更新与存储管理" width="100%" /></a><br/><strong>软件更新与存储管理</strong> |

</details>

## 功能概览

| 环节 | 能力 |
| --- | --- |
| 项目与素材 | 按项目隔离批次和业务数据；导入二维码素材，执行本地识别与用途分析，人工确认或调整候选，再发布素材版本。支持跨批次返工；被打回的门店需重新确认并发布后才能继续分配。 |
| 多设备调度 | 配对采集电脑，分配、回收和重新分配门店；已下载并校验的任务可在暂时断开 Hub 时继续处理，恢复连接后补传结果。 |
| 菜单采集 | 全自动模式由 GUI Agent 导航微信小程序并判断菜单页面；半自动模式由操作人员进入菜单，Worker 完成滚动截图、归档和状态记录。 |
| 任务中心 | 查看素材分析和采集任务、运行进度、逐店结果及历史记录；按任务类型、状态和设备筛选，定位异常门店并处置。 |
| 远程辅助 | 通过受保护的内网 HTTPS 页面控制半自动截图；兼容浏览器支持置顶控制窗，配合远程桌面完成人工导航。 |
| 质量复核 | 按门店检查截图与异常记录，处理待检查和不合格结果；支持重采、打回素材清洗，以及门店清单预览和 Excel 导出。 |
| 成品交付 | 可配置 Hub 合格成品目录。目录是当前有效采集结果的派生视图，按项目隔离；门店整轮替换，不拼接历史截图。结果变为不合格或打回时，对应成品会移出目录。 |
| 通知与告警 | 通知中心汇总待处理事项；可配置浏览器提醒和 SMTP 邮件告警，并查看发送记录。浏览器提醒偏好保存在当前浏览器。 |
| 模型与诊断 | 配置模型服务并测试连接，查看调用次数、Token 用量和已记录费用；检查微信、桌面执行与共享连接状态。 |
| 更新与维护 | 一次授权后执行下载、校验、等待空闲、安装、重启和健康检查；支持立即更新、空闲后更新，以及受支持环境中的历史版本、缓存和日志清理。 |

## 系统架构

```mermaid
flowchart TB
    Browser["操作人员 / 浏览器"]
    Hub["Hub 共享工作台<br/>React + FastAPI"]
    Worker["Windows Worker A"]
    Workers["Windows Worker B … N"]
    HubDB[("Hub SQLite / 素材与已同步结果")]
    Local[("本机任务 / 素材缓存 / 待上传结果")]
    Agent["GUI Agent Node SDK<br/>模型决策与菜单导航"]
    Win32["原生 Win32 驱动<br/>窗口、输入与滚动截图"]
    WeChat["Windows 微信小程序"]

    Browser <-->|管理与审核| Hub
    Browser <-->|本机操作 / 半自动控制| Worker
    Hub <-->|任务分配与结果同步| Worker
    Hub <-->|任务分配与结果同步| Workers
    Hub --- HubDB
    Worker --- Local
    Worker <-->|画面与动作协议| Agent
    Worker --> Win32 --> WeChat
```

- **Hub** 管理项目、素材发布、设备分配、审核及已同步结果；项目归属由服务端校验，设备连接和桌面执行互斥仍是实例级资源。
- **Worker** 保存本机任务、素材缓存和待上传结果。与 Hub 断开时可继续处理已下载内容；全自动导航仍依赖已登录的微信桌面及可访问的模型服务。
- **GUI Agent 与桌面驱动** 分工：Agent 理解画面并决定导航动作，采集服务调用 Win32 驱动执行，负责滚动截图、归档和状态记录。
- **合格成品目录** 根据当前有效任务和门店状态生成，属于可配置的交付视图；重新采集后整轮替换，业务状态始终由服务端记录维护。

## 技术栈

| 层 | 技术与职责 |
| --- | --- |
| Web 控制台 | React 19、TypeScript、Vite、Tailwind CSS 4、OpenAI Apps SDK UI、TanStack Query |
| Hub 与 Worker 服务 | Python 3.12、FastAPI、SQLite；Hub 通过 Docker Compose 部署 |
| 智能导航 | GUI Agent Node SDK：识别微信小程序界面、执行菜单导航及判断页面状态；依赖配置的云模型服务 |
| Windows 桌面 | 原生 Win32 窗口操作、输入与截图；桌面执行由 Worker 控制 |
| 图像与二维码 | Windows 使用 OpenCV、RapidOCR、ZXing-C++；Node 工具基于 `@weapp-vite/qr` 检测小程序圆形码，候选结果由素材业务流程确认 |
| 更新与交付 | Velopack Windows 安装与增量更新、Docker Compose、GitHub Container Registry（GHCR）、GitHub Actions |

## 安装与首次使用

1. 准备 Docker 和 Docker Compose，按 [`deploy/hub/.env.example`](deploy/hub/.env.example) 配置管理员口令、镜像和持久化目录，并使用 [`compose.yaml`](deploy/hub/compose.yaml) 部署 Hub。默认访问端口为 `8766`。
2. 从[最新正式 Release](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/latest)下载 `Yipu.MenuCapture-win-x64-stable-Setup.exe`，在 Windows 10/11 x64 上安装 Worker。启动后通过 `http://127.0.0.1:8765` 操作；登录微信并完成环境检查。
3. 在 Hub 的「采集电脑」中生成配对码，在 Worker 填写 Hub 地址、设备名称和配对码。使用全自动模式前，配置并测试 GUI Agent 模型服务。
4. 在 Hub 创建或选择项目，导入二维码素材并分析、确认和发布；选择门店并分配到在线 Worker。
5. 确认 Worker 显示「可离线采集」，先选一家门店验证采集、同步和截图复核，再开展批量任务。成品目录同步完成后，即可从宿主机目录复制交付。

半自动远程控制的 HTTPS、认证及浏览器要求见[远程控制配置](deploy/README.md#windows-半自动远程控制)。

## 更新与数据管理

- **Windows Worker**：Velopack 管理安装、full/delta `.nupkg` 包与 `releases.win-x64-stable.json` 渠道索引。应用内更新需可用的 Velopack 安装布局、固定发布者信任公钥及部署启用；界面按实际环境展示可用能力。
- **一次授权更新**：选择「立即更新」或「空闲后更新」，由服务端执行包校验、业务空闲检查、安装、重启与健康验证。失败按事务状态进入恢复或回滚流程，具体结果在更新页显示。
- **Hub**：复用 Docker Compose 与 GHCR 镜像分层交付，由独立宿主机更新执行器协调切换、健康检查和恢复；业务容器不挂载 Docker Socket。
- **数据与清理**：程序版本与业务数据分离；按预览范围清理符合保留策略的历史版本、下载缓存及旧日志。普通升级不复制整份业务数据，涉及不可逆迁移时按风险保护必要的数据库恢复点。

## 开发

需要 Python 3.12、[uv](https://docs.astral.sh/uv/) 和 Node.js 22 / npm。

```bash
cd app
uv sync --frozen --python 3.12
npm ci --prefix ui_tars
npm ci --prefix qr_detector
cd web-react
npm ci
npm run dev
```

Python 服务端及 GUI Agent 适配位于 `app/menu_capture/` 和 `app/ui_tars/`；React 源码位于 `app/web-react/`，构建产物位于 `app/web/react/`。二维码检测 Worker 位于 `app/qr_detector/`。前端构建为静态资源，由 Python 服务提供；业务界面运行时无需外部 CDN。

后端开发可在 `app/` 执行 `uv run python -m menu_capture.api.server`。Windows 桌面执行和安装更新需在独立 Windows 测试环境验收。

日常代码 PR 会由 GitHub Actions 自动运行按变更影响分流的轻量源码检查。纯文档变更不构建 Windows 安装包或 Hub 发布镜像；正式 Release 使用独立发布流程。

## 文档与维护

- [文档索引](docs/README.md)
- [合格成品目录说明](docs/delivery/README.md)
- [工程规范与验证策略](docs/governance/engineering-standards.md)
- [GUI Agent 开发说明](docs/architecture/gui-agent-development.md)
- [变更记录](CHANGELOG.md)
- [Issues](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/issues) · [Releases](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases)

## 安全与运行要求

- 仅处理有权访问的菜单素材和门店数据；不要提交模型密钥、访问令牌、客户素材、运行数据库或未脱敏诊断记录。
- Worker 全自动采集需要 Windows 交互桌面、已登录微信、可用网络及已配置的云模型服务。网络离线能力仅覆盖已下载任务的本地处理和结果暂存。
- 设备分配与同步依赖 Hub/Worker 连接。同步完成前，Hub 不会把本机待上传结果视为已同步结果。
