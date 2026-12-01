# 贡献指南

本仓库交付 Windows 生产采集端（Worker）、共享后台（Hub）与 React 控制台。提交前请先阅读 [工程规范](docs/governance/engineering-standards.md) 与 [项目定位](docs/architecture/project-map.md)。

## 环境要求

- Windows 10/11（采集端），已登录微信桌面版。
- Python 3.12，依赖通过 `uv` 管理。
- Node.js 22 / npm（`app/web-react/`、`app/ui_tars/`、`app/qr_detector/`）。
- Docker Desktop（仅 Hub 与容器化验收需要）。

## 本地开发

```powershell
cd app
uv sync --frozen --python 3.12
npm ci --prefix ui_tars
npm ci --prefix qr_detector

# 示例：改动共享路由或同步时
uv run --frozen pytest -q tests/integration/test_server.py tests/integration/test_shared_workbench.py

cd web-react
npm ci
npm run typecheck
npm run test:changed
npm run lint:code
# 涉及前端设计与交互时
npm run lint:design
npm run build   # 仅在提交受影响的 React 静态资源前执行
```

## 分支与提交

- 分支：`feat/<issue>-<描述>`、`fix/<issue>-<描述>`、`chore/<issue>-<描述>`、`docs/<issue>-<描述>`。
- 提交信息：`feat: 中文描述`、`fix: …`、`refactor: …`、`test: …`、`docs: …`、`chore: …`。
- 一个提交只做一件事；不提交密钥、本机配置、运行数据、截图或日志。

## 提交前检查

1. 按改动路径执行必要的 Ruff、类型检查、单测或集成测试；后端可使用 `uv run pytest --testmon` 做影响选测，需要全量时使用 `uv run pytest -n auto`。具体门禁以 [工程规范](docs/governance/engineering-standards.md#静态检查与质量门禁单一事实源) 及实际工作流为准。
2. 涉及前端静态资源时，在提交前生成并核对 `web/react`。
3. 高风险改动在隔离环境验证，Windows 安装/升级验收使用独立测试机或虚拟机；引用仍有效的验收证据。完整 CI 和发布产物按工程规范集中交付。
4. 功能、契约或规范变化时，同步更新受影响文档；纯文档变更仅做必要的差异、链接和配置检查，不单独发布。

## 数据边界

- 采集输出、SQLite 数据库与本机配置属于运行数据，与源码分离；实际位置由运行配置及 `MENU_CAPTURE_HOME` 决定，不提交版本库。
- 如需提交示例数据，只提交脱敏、最小化的测试夹具，放在测试目录内。
- 开发临时文件、隔离环境和 Worktree 的存放及回收遵循 [工作区治理](docs/workspace-governance.md)，不写入源码主仓。

## Pull Request

- 标题与描述使用中文，说明改动动机、实现要点、验证结果与未完成事项。
- PR 自动触发按变更影响分流的轻量源码 CI；不主动触发完整发布工作流。完整 CI 的重跑授权、证据复用与集成交付以 [工程规范](docs/governance/engineering-standards.md#发布与云端构建) 为准。
- 按维护者授权及仓库保护规则合并。生产部署和正式发布分别取得用户明确授权。
- 详见 [SECURITY.md](SECURITY.md) 的漏洞与密钥处理要求。
