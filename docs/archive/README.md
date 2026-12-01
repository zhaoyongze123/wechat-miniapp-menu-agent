# 历史文档归档

本目录保存仍有追溯价值、但已不再作为当前实现的指导性文档。归档只表示“历史参考”，不表示当前行为仍以文中描述为准。

| 路径 | 时间 | 原始位置 | 说明 | 当前替代 |
| --- | --- | --- | --- | --- |
| `2026-11-capture-fixes/spec-only-1-3-pages.md` | 2026-11 | 仓库根目录 `spec.md` | 采集仅截 1–3 页的需求与分析 | [生产交付报告](../releases/react-migration/production-delivery-report.md) |
| `2026-11-capture-fixes/tasks-only-1-3-pages.md` | 2026-11 | 仓库根目录 `tasks.md` | 上述需求的任务拆分 | 同上 |
| `2026-11-capture-fixes/spec-failure-attribution.md` | 2026-11 | `UFS_Menu_Scraper/macos_runner/spec.md`（迁移前路径） | 正式执行失败归因需求 | [回归说明](../governance/menu-capture-regression.md) |
| `2026-11-capture-fixes/tasks-failure-attribution.md` | 2026-11 | `UFS_Menu_Scraper/macos_runner/tasks.md`（迁移前路径） | 上述需求的实施记录 | 同上 |
| `2026-11-react-migration/phase-plan.md` 等阶段报告 | 2026-11 | `docs/react-migration/` | React 迁移阶段的计划、实施与风险记录 | [迁移总结](../releases/react-migration/final-migration-report.md) |
| `2026-11-react-migration/inventory.md` | 2026-11 | `docs/react-migration/inventory.md` | 旧页面功能清单，已由产品规格取代 | [产品规格](../product/README.md) |

| [2026-11-agent-trial/微信小程序菜单导航 Agent PRD.md](2026-11-agent-trial/微信小程序菜单导航%20Agent%20PRD.md) | 2026-11 | `docs/product/` | v0.1 全自动导航试验的历史需求 | [产品规格](../product/README.md)、[GUI Agent 开发规范](../architecture/gui-agent-development.md) |
| [2026-11-repository-governance/repository-audit-2026-11.md](2026-11-repository-governance/repository-audit-2026-11.md) | 2026-11 | `docs/governance/` | #28 仓库治理审计及 #57 历史复扫记录 | [工程规范](../governance/engineering-standards.md)、[工作区治理](../workspace-governance.md)、[安全策略](../../SECURITY.md) |

## 归档规则

- 被新方案完全替代的阶段性需求、调研和实施记录，按 `docs/archive/<年份-月份>-<主题>/` 归档。
- 归档文件保持原内容，不追改结论；在文件头或本索引注明时间、原始位置与替代文档。
- 仍然有效的设计、规范与验收证据保留在 `docs/` 下的正式目录，不放归档区。
- 现行产品需求统一放在 [docs/product](../product/)；已被替代的阶段需求按本索引归档。
