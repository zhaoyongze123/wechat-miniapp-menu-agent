# 变更记录

格式参考 Keep a Changelog，版本号沿用安装包的语义化版本。正式版本与发布范围以 [GitHub Releases](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases) 为准，发布日期使用 Release 的 UTC 日期。未发布的用户可见变更放入 Unreleased，不以源码合并或设备升级代替正式发布；历史安装、更新和回滚描述仅对应当时版本。

## [0.5.23] - 2026-12-01

### 安全

- 升级 Pillow 12.3.0 → 13.0.0、cryptography 46.0.7 → 50.0.2，修复 Dependabot 报告的图像解码与密码学库高危漏洞；无功能变更（#180）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.23)

## [0.5.22] - 2026-11-30

### 新增

- 合格清单支持按截图张数、时间排序；关联当前采集任务的适用门店支持移入待检查、标记不合格、打回重选码及重新排队（#174）。

### 修复

- 修复半自动采集置顶画中画窗口无法选择不合格原因的问题（#174）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.22)

## [0.5.21] - 2026-11-30

### 优化

- Worker OTA 复用已校验包摘要和同卷恢复包硬链接，减少重复哈希及 SQLite 快照 IO；相同 schema_hash 的版本跳过隔离双启，迁移或未知 schema 仍执行隔离验证（#173）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.21)

## [0.5.20] - 2026-11-30

### 修复

- 移除 Windows 进程名全局缓存，避免 PID 复用导致误识别微信小程序窗口（#172）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.20)

## [0.5.19] - 2026-11-29

### 修复

- 根治采集端 `SharedWorker` 后台同步线程因未捕获异常（如 `sqlite3.OperationalError: database is locked` 或其他运行时异常）静默退出导致服务存活但 Hub 判定永久离线的问题：为 `_run()` 增设顶层异常兜底与自动退避重试，并在 `poll()` 显式接管 `sqlite3.Error` 纳入既有迟滞与恢复状态机。
- 修复 Hub 导出预览（不合格门店清单与全量门店名称）偶发超时及全量门店统计口径膨胀问题：Hub 模式直接以当前有效发布任务（`effective_capture_tasks`）作为唯一事实源，消除已被换版/删批次替代的历史任务重复计数，并用覆盖索引 `run_actions_task_run` 消除对十余万行 `run_actions` 表的随机回表。

### 变更

- 工程治理与稳定性提升（#164、#165、#166）：收紧前端 `apiFetch` 类型互斥防止遗漏 `Content-Type: application/json`，接入 Playwright 读写冒烟 E2E 与 OpenAPI-TS 契约门禁，拆解 `uipath_runner` 核心子域并扩大 Pyright 静态门禁覆盖。

- CI/CD 提速（#167、#168、#170）：引入 pytest-xdist 并行、pytest-testmon 影响选测与 main 全量基线，发布阶段按 tree 证明复用已通过的源码门禁。

## [0.5.18] - 2026-11-28

### 修复

- 修复邮件告警配置保存与发送测试邮件请求缺少 `Content-Type: application/json` 请求头导致服务端返回 `422 请求参数无效` 的问题。

## [0.5.17] - 2026-11-28

### 新增

- 通知中心邮件告警成熟化：
  - 支持按采集设备独立配置收件邮箱与投递记录隔离，Worker 端设置可双向同步至 Hub（#159）。
  - 新增 `POST /api/shared/worker/email-test` 与按设备定向测试，Worker 设置页支持一键经由 Hub 发送测试邮件，Hub 设置页支持对单台采集设备发起定向路由测试。
  - `notification_deliveries` 新增前向兼容的 `recipients` 字段，投递审计记录展示实际解析到的收件人列表；邮件正文发生时间改为本地可读时间。
  - 批量采集正常完成时发出 `batch_completed_summary` 通知事件（默认关闭，可在设置页按需启用）。
  - 设置页支持 `?section=` 深链定位，通知中心齿轮按钮与同步异常提醒直接跳转对应分类；浏览器提醒与邮件告警拆分为独立卡片。
  - 邮件设置表单增加常用邮箱预设（163/QQ/腾讯企业邮/阿里企业邮）、每小时/每日限频编辑、客户端邮箱格式实时校验、未保存草稿保护与放弃修改，以及 Worker 模式下折叠“本机断联兜底 SMTP”区。

### 优化

- Worker OTA 升级与数据库防膨胀治理（#160）：优化 SQLite 快照落盘与内存校验，并将全自动/半自动批次结束后的 `run_actions` 调试轨迹自动回收，大幅缩短 OTA 安装准备耗时。
- SQLite 并发读写优化（#161）：消除每次连接重复设置 `PRAGMA journal_mode=WAL` 导致的磁盘阻塞，优化并发读与缓存参数，提升工作台刷新响应速度。

### 修复

- 修复 Hub 端查询设备专属收件邮箱列表时误查 `shared_workers.revoked_at` 列导致 SQL 异常的问题（改为关联 `shared_worker_profiles`）。

## [0.5.16] - 2026-11-28

### 新增

- 统一通知中心增加邮件告警渠道及 Hub/Worker 告警上报（#158）。

### 优化

- 批量采集熔断覆盖连续异常及同原因失败，并细化环境、系统、业务失败分类；减少 Worker 大批量启动查询及返回开销，增强清单拉取重试（#155–158）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.16)

## [0.5.15] - 2026-11-27

### 修复

- 兼容微信 4.x 底部工具栏布局，避免首行短文本被误判为空（#154）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.15)

## [0.5.14] - 2026-11-27

### 变更

- 退役旧 UiPath 工程及 CLI 链路；引入轻量 PR CI、双端浏览器冒烟、版本化 SQLite 迁移、API 可观测性和静态/契约门禁（#150–153）。

### 优化

- 优化 Worker OTA、大数据量 API 性能、微信 DPI 适配与设备环境异常处理（#150–153）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.14)

## [0.5.13] - 2026-11-27

### 修复

- 修复 Worker 执行引擎误报、AI 门店名称 JSON 解析、远程控制白屏及部分操作的角色与项目契约（#148–149）。

### 优化

- 批量化热点查询、补齐索引并优化缓存失效及响应压缩（#148–149）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.13)

## [0.5.12] - 2026-11-27

### 新增

- 统一通知中心、门店名称导出在线预览、半自动 AI 门店名称识别（#140–147）。

### 修复

- 改进 Hub/Worker 心跳与连接稳定性、人工框选裁剪、名称提取和交错组件发布的更新可靠性（#140–147）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.12)

## [0.5.11] - 2026-11-27

### 修复

- 存储治理增加历史恢复包清理范围，修复相关按钮不可用（#139）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.11)

## [0.5.10] - 2026-11-27

### 修复

- 更新前 SQLite 快照容忍并发写入，优化隔离验证、旧快照清理及重启重连提示（#137–138）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.10)

## [0.5.9] - 2026-11-27

### 修复

- 恢复按钮与筛选样式，并优化 Hub 状态查询（#136）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.9)

## [0.5.8] - 2026-11-27

### 修复

- 修复静态分包资源未放行造成的双端白屏（#135）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.8)

## [0.5.7] - 2026-11-27

### 修复

- 修复 Worker 读取新项目分配时的项目不存在错误，减少状态接口 N+1 查询（#133–134）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.7)

## [0.5.6] - 2026-11-27

### 修复

- 修复 Worker OTA 系统代理及 Hub 分析期间前端加载超时；优化路由加载、任务查询与多包构建清单兼容（#131–132）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.5.6)

## [0.5.5] - 2026-11-27

### 修复

- 修复 Windows Velopack 安装后校验路径偏差：`recovery.verify_release()` 由错误路径 `current/web/react/` 修正为与 `build.ps1` 真实打包结构一致的 `current/app/web/react/`，并区分前端入口缺失与哈希不匹配错误信息；同步修正集成测试 fixture 反映真实打包目录布局，解决 `v0.5.3 → v0.5.4` 增量重建并重启后触发 `recovery_required` 的故障（#88、#32）。
- 修复 macOS 中文 locale 下 `recovery.process_created_at()` 解析 `ps -o lstart=` 失败的问题（强制 `LC_ALL=C`）。

### 变更

- 新增组件化独立构建、发布与更新能力（#119）：`deploy/tools/change_plan.py` 输出组件影响范围（`build_windows` / `build_hub` / `components`），`windows-release.yml` 支持按变更自动或通过 `components` 参数选择 `both` / `hub` / `windows` 独立构建与跨 run 复用；`velopack_trust.py` 与 `updates.py` 支持仅 Hub（顶层 Ed25519 `trust`）与仅 Windows（空 `assets` + `velopack.trust`）签名清单，单组件发布不会触发无关组件构建与客户端误更新。
- 优化 Windows Velopack 打包速度（#119）：CI 构建排除临时目录免受 Windows Defender 实时扫描，`build.ps1` 运行环境缓存升级至 `v2` 并裁剪 `node_modules` 与 Python 标准库中的非运行期文档/测试文件，显式指定 `--delta BestSpeed` 并输出文件数与分阶段耗时。

## [0.5.4] - 2026-11-27

### 新增

- Hub 素材清洗在 Linux 复用与 Windows 相同的 OpenCV + ZXing-C++ + 圆形小程序码 worker 检测能力，macOS 继续使用 Apple Vision；方形二维码、圆形小程序码、OCR、候选质量评分与推荐规则保持一致。
- 新增检测器能力预检与异常分层：检测器不可用时拒绝创建清洗任务；单图异常仅该店复核；系统性检测失败不再以 `completed` 呈现，并在批次摘要中记录检测能力与统计。

### 修复

- 修复 Hub 在 Linux 上因缺少检测依赖导致素材清洗直接失败、且失败被吞并为门店级错误后任务仍显示成功的问题。
- 修复清洗清单持久化丢失 `square_checked`/`square_ms`，导致已扫描门店数与耗时统计为 0 的问题。
- 修复 Hub 回滚前的数据库架构探针在只读挂载卷上读取 WAL 库时首次读表即报 `unable to open database file`，把系统性读取失败误判为架构不兼容并拒绝回滚的问题；探针改为整体兜底复制 `-wal` 到临时目录读取，并对 checkpoint 竞争做有界重试。

### 变更

- CI/CD 采用变更感知分类与复用源码门禁（`source-checks.yml`、`change_plan.py`），支持按源 run 跨 run 复用已验收候选产物，正式清单 commit 绑定源产物。
- 恢复 Delta 生成：0.5.4 起正常发布增量包，客户端从 0.5.3 走真实增量下载、重建、自动安装与重启恢复。

## [0.5.3] - 2026-11-27

### 新增

- 发布流程新增 `full_only` 参数（默认 false）：开启时跳过历史包下载，并使用 Velopack 原生 `vpk pack --delta None`，本次只产出 Full 与 Setup。

### 修复

- Windows OTA 适配层与 Velopack 1.2.161 契约收敛：本地待安装包与恢复包改为按“已验证产物身份记录”核验实际大小与 SHA-256，不再以包内 `release-manifest.json` 作为信任依据；修复差分重建包被整包摘要误拒、连续增量升级重复下载上一版 Full、下载完成后重试死循环、坏缓存无限重试与恢复包路径跟随链接等问题。
- 调用 SDK 前核验差分基线版本、文件名与实际摘要；签名 Delta 白名单之外的链路回退官方 Full；下载成功后按“签名 Full”或“已核验基线+签名 Delta”固化产物身份。
- unsigned 开发构建单独标记，生产模式不再复用未签名包作为目标缓存、Delta 基线或恢复依据；恢复包保留当前版本与实际回滚目标，临时完整包落位后清理。

### 变更

- 0.5.3 为一次性全量过渡版本：不生成 Delta，旧客户端需使用官方 Setup 完成一次覆盖升级；下一次正常业务版本恢复 Delta 生成并验证真实增量链路。

## [0.5.2] - 2026-11-26

### 修复

- 多项目交付目录迁移：历史 1334 家合格门店统一并入 `项目/legacy/合格/`，`MENU_CAPTURE_DELIVERY_ROOT` 指向容器内挂载根、`MENU_CAPTURE_DELIVERY_HOST_PATH` 指向宿主机挂载根，消除多一层 `合格` 的嵌套路径；旧版扁平 `合格/<门店>/` 不再写入或重建。
- 合格清单路径显示：选择项目后 `host_path` 指向该项目实际交付目录，复制路径、前端展示与门店详情保持一致。

### 变更

- 迁移以 `delivery-index.json` 权威记录建立门店映射，逐店核对文件清单与 SHA-256；已同步成品与新目录同盘 rename，不重新复制图片。无项目身份的旧索引条目仅在对应项目条目目录与内容摘要一致时收敛。
- 备份策略收紧为强制规则：日常升级不创建业务数据备份，禁止全量复制数据卷、生产数据目录与交付目录，仅不可逆数据风险允许最小 SQLite 一致性恢复点。

## [0.5.1] - 2026-11-26

### 变更

- 正式渠道软件更新改为静态签名清单发现：客户端读取 `releases/latest/download/update-manifest.json` 并用既有 Ed25519 公钥验签，不再调用 GitHub REST API，消除匿名配额耗尽导致的更新检查失败。
- Windows 增量下载改用 Velopack `HttpSource`，固定到 `releases/download/v<已验签版本>/` 版本目录；保留相邻版本 Delta、跨版本 Full 兜底、包摘要校验与官方 `Update.exe` 安装重启链路，不引入自研 OTA。
- 预览渠道仍使用 GitHub Release 列表以获得预发布版本；生产正式渠道与 Velopack 客户端均不再依赖 GitHub REST API。

## [0.5.0] - 2026-11-26

### 新增

- Issue #85 门店名称伴随提取：把 `observed_store_name` 并入统一动作输出（每轮必填，`null` 表示无新信息，空字符串撤销），补充普通动作与 terminate 完整示例；宿主继续容忍缺失，不增加模型调用或 GUI 操作。真实单店与 5 店样本验证 3/5 落库并进入离线 outbox，分店名称仍以页面实际展示为准。
- Issue #102 多项目工作空间：以稳定项目 ID 隔离批次、素材、审核、任务和交付视图；新增项目切换与管理页面/API、项目范围业务查询、归档只读约束和独立 Worker 能力协商。旧批次迁入固定历史项目并保留业务 ID；项目交付投影写入 `<bind mount root>/项目/<project.code>/合格/`，未知历史归属待核验。本地自动化回归已通过；尚未进行真实 Hub/Windows Worker 联机、现网数据库迁移/旧版回滚、生产目录与业务验收。
- 设置中心「软件更新」改为一次授权：点击「立即更新」或「空闲后更新」后，服务端自动完成下载、校验、等待采集结束、安装、重启与健康检查，页面关闭后仍在后台继续；`GET /api/updates/status` 新增 `flow` 统一进度，支持取消与失败重试。
- 新增 `POST /api/updates/update` 与 `POST /api/updates/update/cancel`；授权记录复用持久化安排，进程重启后仍有效，下载中断自动续传一次。
- 新增 Hub 合格成品目录同步服务（#73）：自动维护宿主机 Bind Mount 的「合格」交付目录，一店一目录、只保留最新有效整轮的完整菜单截图；首次部署自动初始化共享结果、旧输出与历史来源存量，支持断点续传与核对摘要。
- 质量审核新增「合格清单」视图：合格门店统计、成品目录状态与打开/复制路径、初始化核对与排除项、门店表格与截图预览。
- 修复合格目录数据一致性：成品逐字节复制并校验 SHA-256，禁止按大小相同复用旧轮次截图；历史 `output/`、`legacy-sources/` 必须先经权威业务记录核实，未确认目录进入「待核验」而不纳入；门店身份改为批次+门店，避免同名跨批次误合并；发布前复核任务代次与合格状态，期间变更则放弃发布；周期抽检按内容摘要识别同尺寸篡改并重建。
- 修复从 0.2.x 升级与回滚的启动兼容：旧版守护进程升级时仍以 `-m menu_capture.server` 启动新版本，新版保留同名兼容入口并转发到 `menu_capture.api.server`；新版守护进程回滚到 0.2.x 时按目标目录自身布局选择启动模块，回滚校验也接受旧版布局。

### 变更

- Issue #92 高频交付与构建缓存：Dockerfile 版本元数据后移、Buildx GHA 分层缓存、Windows 运行环境/Velopack/启动器/运行时下载缓存、CI 构建去重，候选镜像只构建与归档一次；冷缓存构建 7m51s，热缓存 5m27s。
- 软件更新高级诊断显示服务端实际选择的增量补丁或完整安装包、补丁基线、更新包大小及全量回退原因；不伪造 OCI 镜像的网络下载百分比。
- 更新界面按手机系统更新逻辑收口：首屏只保留版本、更新说明摘要、进度与主操作；发布渠道、自动检查/下载、保留数量、下载详情、安装日志、Release 资产与 SHA-256 收进「高级设置与诊断」。
- 更新完成后确认运行版本已是目标版本，再自动刷新页面加载新版前端。
- 按 Issue #32 最新范围取消 Hub 远程触发其他电脑安装与多设备分批安装编排；独立发布签名、Hub 镜像归档定时治理、历史技术方案清理暂缓。既有 Release 清单校验、SHA-256 与 Windows 签名状态检查保持不变。

## [0.4.0] - 2026-11-26

### 变更

- Windows OTA 迁移至 Velopack，Hub 更新执行器复用 Docker 原生能力；明确基础设施技术选型与复用优先原则（#100、#103）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.4.0)

## [0.3.4] - 2026-11-25

### 新增

- 历史 Inno 阶段新增文件级增量更新交付及诊断信息，Hub 展示 OCI 分层交付阶段。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.3.4)

## [0.3.3] - 2026-11-25

### 变更

- 建立旧 Windows 文件级增量更新可信基线，修复 Hub 结果附加信息与旧 Worker 的写入兼容。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.3.3)

## [0.3.2] - 2026-11-25

### 新增

- GUI Agent 导航伴随提取门店名称，增加历史 Windows 文件级增量与 Hub OCI 分层交付（#85、#88）。

### 修复

- 修复 OTA 死锁、共享派单诊断误报和 Linux 集成验收问题（#84、#87、#91）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.3.2)

## [0.3.1] - 2026-11-25

### 优化

- 版本目录体积改用缓存和后台统计，避免更新状态接口阻塞（#82）。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.3.1)

## [0.3.0] - 2026-11-25

### 新增

- 引入一次授权更新、Hub 合格成品目录及质量审核合格清单。

### 修复

- 修复旧版 0.2.x 升级与回滚启动兼容问题。

[正式发布记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases/tag/v0.3.0)

## [0.2.2] - 2026-11-24

基于 `0.2.0-rc.3` 生产使用反馈的补丁版本，不改变业务规则与数据模型。

### 修复

- 共享端采集工作台恢复门店详情入口：待采集、已截图、待检查、不合格与待重新选码门店均可查看当前任务二维码、分配记录与采集结果。
- 任务中心批次范围改为最多两行摘要，完整批次与版本仍在任务详情中查看，避免窄列撑高表格。
- 远程置顶控制窗提示音：受限路由只轮询已授权接口，后台声音不依赖桌面通知权限，播放失败不消耗提醒事件。
- Apps SDK UI / Radix Select 下拉层级，以及吸顶表头、固定列、弹窗的层级关系统一。

### 变更

- 公共 `AppDataTable` 支持明确列宽、左右固定列与长文本省略；Hub/Worker 工作台、分配记录、采集电脑、任务中心、素材清洗、返工与质量审核统一应用。
- 门店目录名解析兼容全角下划线、全角小数点/逗号坐标、LCA 段与空格变体；无法可靠解析时保留原始名称并在列表内省略。
- 质量审核门店名称与状态徽标分行展示，避免徽标挤压门店名称。

### 升级与回滚

- 升级：`MenuCapture-Setup-0.2.2-win-x64.exe /VERYSILENT /SUPPRESSMSGBOXES`。
- 回滚：`<安装目录>\rollback.ps1 -Version 0.2.0-rc.3`。
- 数据兼容：设备身份、模型配置、历史运行、批次进度与待上传结果保持不变。

## [0.2.0-rc.3] - 2026-11-24

首个可生产部署的 React 版本，已在本机生产采集端完成升级与回滚验收。

### 新增

- React 成为唯一业务前端，控制台、质量审核、任务中心与采集工作台全部迁移。
- 远程置顶控制窗、通知与声音提醒、连续处理开关（#26）。
- 任务详情逐店筛选、图片查看器与快捷浮层（#8）。
- 共享端全局任务汇总与跨设备采集结果同步展示（#21）。

### 修复

- 质量审核打回素材的清洗批次关联错误，支持批量撤销不合格（#3）。
- 门店级素材版本与采集状态耦合导致的串批问题（#20）。
- Windows 安装器版本号写入、`MENU_CAPTURE_HOME` 覆盖与依赖下载不稳定（#17）。
- 升级验收脚本按实际监听进程核对版本，修复旧守护进程残留导致的升级误判。

### 变更

- 删除 Vue 旧前端、`web-ui` 与迁移期路由；服务端只提供 Vite manifest 内资源。
- 生产发布保留版本目录并存，新增 `rollback.ps1` 回滚入口。
- 仓库工程规范化：运行产物退出跟踪、文档归档、Ruff 门禁与治理文档（#28）。

### 升级与回滚

- 升级：`MenuCapture-Setup-0.2.0-rc.3-win-x64.exe /VERYSILENT /SUPPRESSMSGBOXES`。
- 回滚：`<安装目录>\rollback.ps1 -Version 0.1.2`。
- 数据兼容：设备身份、模型配置、历史运行与待上传结果保持不变。

## [0.1.2] - 2026-11

生产基线版本（Vue 控制台 + Windows 原生执行）。保留安装目录与回滚能力，不再接受功能变更。

## [0.1.1] - 2026-11

安装器与数据目录修复版本。

## [0.1.0] - 2026-11

首个 Windows 安装包版本。
