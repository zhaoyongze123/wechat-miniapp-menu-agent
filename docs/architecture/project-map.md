# 系统架构与项目地图

本文件说明系统职责、源码入口与关键数据关系。产品概览及启动方式见 [README](../../README.md)，开发与验证规则见 [工程规范](../governance/engineering-standards.md)。

## 系统职责与数据流

- Hub：项目、素材分析与发布、任务分配、结果同步、质量审核、成品交付；不操作采集电脑桌面。
- Worker：任务下载与本机缓存、全自动/半自动采集、人工标注、结果持久化及补传；Windows 原生桌面执行。
- GUI Agent：自主导航并判断业务终态；宿主提供通用工具、校验执行边界并完成滚动截图。详见 [Agent 开发规范](gui-agent-development.md)。

```mermaid
flowchart LR
    A[Hub 导入与清洗] --> B[确认二维码并发布]
    B --> C[按门店分配]
    C --> D[Worker 下载并校验]
    D --> E[导航与滚动截图]
    E --> F[本机结果与待补传]
    F --> G[Hub 同步与审核]
    G --> H[项目级成品目录]
    G -->|重新选码| A
    G -->|重新采集| C
```

## 源码入口

| 路径 | 职责 |
| --- | --- |
| [app/menu_capture](../../app/menu_capture/) | Python 后端与执行器 |
| [app/web-react](../../app/web-react/) | React 源码、页面、公共组件和 API 客户端 |
| [app/web/react](../../app/web/react/) | 随代码提交的前端构建产物 |
| [app/ui_tars](../../app/ui_tars/) | GUI Agent SDK 适配 |
| [app/qr_detector](../../app/qr_detector/) | 小程序圆形码检测 |
| [app/tests](../../app/tests/) | 单元、集成、契约、性能及平台回归 |
| [deploy](../../deploy/) | 安装器、Hub 容器、升级与发布工具 |
| [.github/workflows](../../.github/workflows/) | 源码 CI、基线回归、候选集成与发布 |

## 后端领域

以下路径相对于 `app/menu_capture/`；新增代码优先进入已有领域，跨领域通过明确接口协作。

| 领域 | 职责 |
| --- | --- |
| `api/` | FastAPI 装配、请求校验、权限、路由与响应；入口 `server.py`，专项路由位于 `routers/`、`shared_routes.py` 和 `notification_routes.py` |
| `projects/` | 项目身份、归属与归档边界 |
| `materials/` | 素材、候选、分析任务、发布版本及返工 |
| `capture/` | 采集轮次、单店执行及截图输出；现役执行器保留历史文件名 `uipath_runner.py`，不依赖旧 UiPath CLI |
| `agent/`、`desktop/`、`vision/` | Agent 协议、桌面操作、窗口身份、图像识别与模型调用 |
| `annotation/`、`quality/` | 人工标注、失败归因与结果质量 |
| `shared/` | Hub/Worker 分配、设备、同步及共享历史 |
| `notifications/` | 通知及告警 |
| `updates/` | 更新发现、下载、安装、恢复与清理 |
| `storage/`、`core/` | SQLite、迁移、日志、配置、连接及运行环境 |

## 业务身份与事实源

- Project → Batch → Store：项目 ID 是隔离键，批次与门店稳定身份用于关联；项目 code 用于交付路径，显示名称不作身份键。
- 素材发布版本与采集任务状态分离。实际送出的二维码像素发生变化才视为门店素材变化；打回重选后暂停新分配，重新发布后才允许新采集。历史轮次保留。
- 分配 ID、任务 ID、运行 ID 分别标识派单、任务与采集轮次；不得用文件名或显示名称替代。一个新轮次可跨批次但不能跨项目。
- Hub 的 SQLite 和有效任务是共享业务事实源；Worker 本机队列、缓存及 outbox 是本机事实源。完成采集不等于 Hub 已接收，迟到或失效的旧结果不覆盖当前任务。
- 设备、连接、桌面互斥是实例级资源；归档项目保留读取，禁止新增业务写入。
- 合格成品是服务端业务状态派生的可重建视图，按项目隔离、整轮覆盖，不拼接历史截图。具体目录契约见 [成品交付](../delivery/README.md)。

## 专项规范

[接口契约](api-contracts.md) · [角色矩阵](role-matrix.md) · [产品规格](../product/README.md) · [设计体系](../design-system/README.md) · [文档索引](../README.md)
