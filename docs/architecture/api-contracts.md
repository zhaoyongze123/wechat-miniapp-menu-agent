# API 与同步协议契约

本文件仅维护接口的跨层语义、鉴权及兼容边界，不手写路由清单、字段表或源码行号。角色职责与业务生命周期见 [角色矩阵](role-matrix.md)。

## 唯一事实源

| 内容 | 入口 |
| --- | --- |
| HTTP 路由、参数校验、鉴权及业务条件 | [api/server.py](../../app/menu_capture/api/server.py)、[routers](../../app/menu_capture/api/routers/)、[shared_routes.py](../../app/menu_capture/api/shared_routes.py)、[notification_routes.py](../../app/menu_capture/api/notification_routes.py) |
| 请求与响应结构 | [schemas.py](../../app/menu_capture/api/schemas.py)、[OpenAPI](../../app/openapi.json) |
| 前端调用与生成类型 | [client.ts](../../app/web-react/src/api/client.ts)、[generated.d.ts](../../app/web-react/src/api/generated.d.ts) |
| 契约与兼容验证 | [测试目录](../../app/tests/)、[工程规范](../governance/engineering-standards.md) |

OpenAPI 描述已声明的 HTTP 结构，不替代服务端授权、业务状态、文件校验及机器协议的运行时约束。接口改动同步源码、OpenAPI 和生成类型；通过现有契约门禁，不另维护人工端点清单。

## 传输与鉴权

- Hub 管理端使用 Host 允许列表及 Basic admin 认证；Worker 普通控制台仅本机访问。健康检查与机器协议按服务端专门路径处理。
- 浏览器写操作通过 `/api/session` 取得 `X-Capture-Token`，由服务端校验令牌和 Origin（远程入口要求 HTTPS 同源）；不把令牌写入 DOM、日志或静态文件。
- Worker 使用一次性配对码换取设备凭证，之后机器协议以 Bearer 认证及资源归属校验为准；浏览器不持有机器凭证。
- 远程半自动控制使用独立 HTTPS Host、Basic operator 认证、独立会话令牌和路由/方法白名单。仅开放受控半自动状态、截图、判退及门店名称相关操作，不提供通用远程桌面执行或管理权限。
- 前端导航限制不替代服务端角色判断、项目归属及写入资格检查。安装期间阻止与更新冲突的业务操作；内部执行器接口不作为公开控制能力。

## 响应、重试与缓存

- 区分参数错误（400/422）、认证失败（401）、访问拒绝（403）、资源缺失（404）和业务冲突（409）；具体错误码及响应结构以 handler 为准。批量操作按实际成功/失败明细确认，不以 HTTP 2xx 推断全部成功。
- 前端保留业务错误及冲突明细；仅在明确会话令牌失效且满足客户端重试条件时刷新令牌重试。网络超时、状态冲突或动作结果未知时先回读事实，不盲目重复写入或桌面动作。
- 列表的分页、筛选、排序及总数由接口定义；大数据量状态优先使用 `/api/status/summary` 和 `/api/status/tasks`，不默认拉取完整历史。
- 业务数据、会话、HTML 和证据按服务端 no-store 策略处理；受控内容哈希静态资源允许 immutable 缓存。文件证据按资源归属及路径校验读取，不泄露凭据、内部堆栈或客户原始数据。

## Hub/Worker 协议

- 配对、同步、运行历史、素材下载与结果上传由 `shared_routes.py` 及 `shared/` 实现。能力协商使用 `X-Worker-Capabilities`（如 project_scope、run_history、run_summary、software_status），不能仅凭产品版本推断能力。
- 支持项目范围的双方按协商后的项目、批次、分配与任务身份交换数据；旧协议保留历史单项目兼容边界。未知或不一致的归属拒绝写入，不以名称猜测。
- 下载素材需验证源文件摘要，缓存复用不等于新分配已登记。结果上传按设备与分配身份、文件内容校验和 ACK 语义处理；重复相同结果幂等，冲突拒绝，失效旧结果保留历史。
- 运行历史、设备摘要与同步结果不是同一个事实源；Worker 断线仍可处理已有可执行分配，结果先进入本机持久队列，恢复连接后重试。只有 Hub 实际接收才确认共享结果。
- 新协议、数据结构或兼容规则变更应验证混合版本、离线补传、幂等、拒绝路径与安全回滚。软件更新契约见 [updates](../updates/README.md)。
