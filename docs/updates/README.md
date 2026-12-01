# 软件更新与版本生命周期

本文件定义现行发布、下载、安装、恢复与清理契约。Windows 采用 Velopack，Hub 采用独立宿主机 Docker 更新执行器。是否可安装由设备实际环境、信任根、部署配置、事务及业务空闲资格决定，不能以源码存在或 Release 发布推断已部署。

## 事实源

| 内容 | 入口 |
| --- | --- |
| 发现、下载、状态、清理 | [updates.py](../../app/menu_capture/updates/updates.py) |
| 资产身份与签名 | [velopack_identity.py](../../app/menu_capture/updates/velopack_identity.py)、[velopack_trust.py](../../app/menu_capture/updates/velopack_trust.py) |
| Windows 安装与恢复 | [update_install.py](../../app/menu_capture/updates/update_install.py)、[install_transaction.py](../../app/menu_capture/updates/install_transaction.py)、[recovery.py](../../app/menu_capture/updates/recovery.py)、[启动器](../../deploy/windows/MenuCaptureLauncher.py)、[看门狗](../../deploy/windows/update-watchdog.ps1) |
| Hub 更新与保留 | [hub_updater.py](../../deploy/hub-update/hub_updater.py)、[hub_retention.py](../../deploy/hub-update/hub_retention.py) |
| 构建及正式产物 | [windows-release.yml](../../.github/workflows/windows-release.yml)、[build.ps1](../../deploy/windows/build.ps1)、[Releases](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/releases) |

旧 Inno/自研文件补丁、Phase 0–P2 计划及旧阶段验收见 [历史版本记录](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/blob/ca16d529febf73c8d1e4594785936315112579db/docs/updates/README.md)，不作为当前安装指令。

## 一次授权更新

- 设置中心「立即更新」或「空闲后更新」：`POST /api/updates/update`，mode 为 immediate 或 idle。前者立即开始准备，后者等待业务空闲；均必须通过最终空闲和安全校验，不能强制终止采集或标注。
- 授权持久化，服务重启后继续按实际状态恢复；下载、等待、安装、重启、校验及恢复以 `/api/updates/status` 的 flow 及事务状态为准。关闭浏览器不取消任务；进入不可取消的安装阶段后拒绝取消。
- 自动检查与自动下载独立；默认检查开启、下载关闭，自动下载不授权安装。前端确认运行版本及健康后才显示完成并加载新版前端，失败/已回滚/需人工恢复分开。
- Hub 仅汇总软件状态、分发目标版本元数据及推广范围，不远程触发其他设备安装。产品交互见 [页面规格](../product/pages/updates.md)。

## 发布、发现与信任

- 固定 GitHub 仓库，stable 排除 draft/prerelease，preview 可选预发布与正式版。按 SemVer 比较，禁止自动降级。稳定渠道优先静态 `releases/latest/download/update-manifest.json`；latest 缺本端资产时可回退查询 Release 列表，寻找本端兼容版本。preview 使用 Release 列表。失败保留最近成功信息及过期状态，不能冒充已是最新。
- 正式 Release 包含 `update-manifest.json`，其版本、渠道、commit、最低支持版本、回滚策略与资产身份必须一致；运行时 `release-manifest.json` 用于核验安装目录真实身份。具体字段及生成规则以源码和正式清单为准，不另维护可误用的手写 JSON。
- Windows 资产由 Velopack 扩展登记 Setup、full/delta .nupkg 与渠道 index（win-x64-stable/preview）；不得用旧 windows_installer 契约冒充。仅 Hub 发布使用顶层 Ed25519 trust，Windows 发布由 velopack.trust 保护外层策略与扩展；组件独立发布可能不含另一端资产。
- SHA-256 只证明字节完整性，Ed25519 绑定发布者身份与策略；客户端使用固定公钥，缺签名、未知信任根、身份或策略不一致的正式更新拒绝。私钥由受控发布环境提供，不提交或回显；开发豁免不构成生产签名。Ed25519 清单签名不等于 Windows Authenticode 证书签名。
- 只接受固定仓库、可信 HTTPS 下载地址、版本归属、声明大小、匹配平台/架构和摘要；重定向受限。缺清单或资产不兼容不得提供安装。签名及安全门禁不得因更新失败而降级绕过。
- 构建用 vpk 生成增量，full_only 用于经确认的全量过渡；source_run_id 复用已验收且身份一致的候选产物；components 按影响选择 Hub/Windows。正式发布与 CI 证明复用规则见 [工程规范](../governance/engineering-standards.md)。

## Windows Worker

- 安装布局为 Velopack 管理的 current、packages 等目录，与可写业务数据根 MENU_CAPTURE_HOME 分离。应用内安装仅在 Windows Worker、受支持布局、固定信任根、启用 MENU_CAPTURE_ALLOW_SELF_UPDATE 及可用执行器时开放；以服务端返回的资格为准。
- 使用官方 UpdateManager 发现、下载、重建 delta 或回退 full。基线必须匹配当前版本、渠道与可信恢复包身份；不能由旧 Inno 文件补丁构造 Velopack 恢复基线。下载前后校验资产身份及完整包，不自研差分应用。
- 安装前准备可信旧版恢复包与必要 SQLite 一致性基线；包摘要复用、同卷硬链接等优化不能放松身份校验。中小 SQLite 库按 recovery.py 的条件（当前 256 MiB 阈值）在内存完成一致性快照及元数据校验，顺序落盘；不复制整份业务数据。
- `data/update-install.json` 是安装事务事实源，事务 ID、目标/上一版本与 commit、恢复资产、数据库基线与进程证据共同决定迁移。事务锁及业务闸门保护并发、取消与陈旧请求；只有受控本机关闭协议可在合法事务中停止业务进程。
- 外部启动器/恢复协调器与独立于 current 的看门狗完成 SDK 交接、进程核验、健康检查、失败诊断与恢复；看门狗本身不是任意目录切换或解包工具。超时不能直接解锁，未知进程或损坏事务进入恢复阻断。
- 候选版本验证 release-manifest 身份及前端摘要；当新旧可信包的 schema_hash 均非空且相同、未强制隔离验证时，可跳过隔离副本双启动（#173）；否则在与真实数据、current、packages 分离的验证目录检查数据库、启动及兼容性。无论是否跳过，仍须核对真实 Worker 健康、目标版本/commit 并完成事务后放行业务写入。
- 回滚必须重新确认候选进程退出、业务端口释放、旧包实际渠道与摘要、数据库兼容性及事务状态；不以版本字符串或超时推断回滚成功。不支持直接 --rollback-to 或手工覆盖 current。

## Hub

- 宿主机执行器独立于容器，固定 Compose project、service、数据卷与镜像仓库，不暴露 Docker Socket 或任意命令给业务容器。通过 HUB_UPDATE_URL/TOKEN 配对，执行器使用 Bearer 及允许来源网段，禁止公网开放。
- OCI 能力由宿主机配置 HUB_UPDATE_REGISTRY_REPO 并显式协商；按固定 repo@digest 拉取 linux/amd64 镜像，核对 RepoDigests/平台后标记版本并切换。支持 OCI 时不重复下载完整归档。普通模式失败可回退签名清单登记的完整归档；HUB_UPDATE_REQUIRE_OCI=1 时拒绝归档兜底。能力缺失按真实协商结果处理。
- 归档模式下载到受控目录，断点续传校验 Content-Range、长度、ETag/If-Range；不一致则按现有策略重新下载。磁盘预检、大小及 SHA-256 校验后 docker load，再复用同一 Compose 数据卷执行 up --no-build -d。核对健康与真实版本，失败按事务恢复。
- 回滚前获取数据库结构基线，旧表/列/约束被删除改写、触发器或视图变化、未知结构及不兼容扩展时阻断回滚，标记 needs_manual_recovery。仅已知兼容扩展可自动回退；不因为 Docker 容器成功启动就宣称业务恢复。
- `hub-update.json` 和审计日志记录宿主机真实事务；具体接口、参数、环境变量见执行器源码及 [部署指南](../../deploy/README.md)。

## 多设备分发与清理

- Worker 按协商能力上报软件状态；Hub 汇总并在缓存新鲜时提供目标元数据。Worker 必须二次核验签名、版本、渠道、平台及资产，异常回退本机检查；未上报/离线不能显示已是最新。
- `/api/shared/update-rollout` 的 all/batch 只决定 Hub 元数据分发，不启动远程安装；未被分发的设备仍可本机检查。解除配对/移除按实际状态退出分发范围。
- 清理统一先预览后确认，实际候选由服务端重新计算；支持范围以接口为准（历史版本、下载缓存、日志、recovery 历史恢复包）。Velopack 管理自己的版本目录，不由业务程序直接删除 current/packages。
- 保护当前运行、待安装、在途下载、回滚目标及必要恢复包；安装/下载活动期拒绝冲突清理。拒绝符号链接及越界路径；失败如实记录，不扩大范围。
- Hub 宿主机镜像与归档由 hub_retention.py 管理：默认 dry-run，确认后 --apply --confirm prune；保护当前/容器引用、事务目标与上一版本及保留策略，不删除容器、卷、业务数据或正式 Release。

## 运维及异常恢复

- 首次安装及旧框架迁移遵循 [部署指南](../../deploy/README.md)，先在独立 Windows/Hub 隔离环境验证。普通升级不复制整份运行目录、素材、截图或数据卷；程序自动生成的最小事务恢复点不要求再手工备份。额外数据保护须符合 [工程规范](../governance/engineering-standards.md#发布与备份的风险分级)。
- 生产升级需授权且业务空闲；记录真实版本、健康、配置与待补传状态。先验证适当设备/服务再推广，离线设备不标记完成。
- Windows 事务进入 recovery_required 时停止推广，核对业务与 Update.exe 进程、端口、事务 ID、恢复包摘要/旧渠道/commit、SQLite 基线与现有业务写入；未证明兼容或存在新数据时禁止覆盖数据库。经授权使用可信旧包和官方恢复入口，核对目标版本、commit、健康及必要数据完整性后才解除恢复阻断。
- Hub 回滚经宿主机受控执行器或维护者授权的隔离验证方案，保持原卷及 Compose project；兼容性不明时人工恢复。不得 down -v、prune 数据卷或手工覆盖运行目录。
- 发布记录、CI 通过、隔离 OTA、生产设备更新、真实业务验收分别记录，不互相替代。历史 v0.3.1 OTA 仅为旧框架证据，后续版本按其实际 PR/Release 及现场验收判断。
