# 产品体验设计规格（L5）

现行产品规范定义用户任务、业务语义及页面差异，不是实现或现场验收报告。角色与业务状态以 [架构契约](../architecture/role-matrix.md) 为准；通用视觉与交互规则见 [设计体系](../design-system/README.md)。用户操作说明由产品手册维护，不在这里重复写教程。

## 页面索引

| 界面 | 主要任务 | 规格 |
| --- | --- | --- |
| 全局壳层与项目 | 切换/管理项目、活动任务及通知 | [全局与导航](pages/global.md) |
| Hub 采集工作台 | 选店、分配、查看进度 | [共享调度](pages/hub-workbench.md) |
| Worker 采集工作台 | 启动/控制本机采集、同步 | [本机采集](pages/worker-workbench.md) |
| 设备、分配 | 配对、占用、回收与再分配 | [设备与分配](pages/devices-assignments.md) |
| 任务中心 | 查轮次、定位逐店结果并处置 | [任务中心及详情](pages/task-center.md) |
| 素材 | 导入、分析、选码、发布、返工 | [素材清洗](pages/materials.md) |
| 质量 | 查证据、判断、处置并连续处理 | [质量审核](pages/quality.md) |
| 人工标注 | 标注画面和真实动作 | [人工标注](pages/annotation.md) |
| 远程控制 | 半自动等待与快速操作 | [远程控制](pages/remote.md) |
| 设置 | 配置实例、浏览器偏好、模型 | [设置与模型用量](pages/settings.md) |
| 软件更新 | 安全完成版本更新与清理 | [软件更新](pages/updates.md) |
| 环境诊断 | 找到阻塞和恢复方法 | [诊断](pages/diagnostics.md) |

共用约束：[业务对象与文案](experience-contract.md)；[用户任务验收](acceptance.md)。页面规格为业务布局约束，不是像素稿；复用项目既有组件，允许响应式合理重排，不改变信息层级及功能可达性。

## 维护规则

- 每个页面规格仅保留独立业务职责、特有交互及验收条件。通用规则引用设计体系，接口字段引用 OpenAPI 与源码。
- 改动业务语义、权限、数据或生命周期须由维护者确认；不得为美化删除功能。当前源码与既定规格有差异时，明确标注待核实，不凭文档推断已实现。
- 按受影响用户情境复用验收证据，不重复截图或验证；历史 #58 调研与实施背景见 [原始规格](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/blob/5ca9c1c41151404f7eded9ad90723fd866532fe8/docs/product/README.md)。
