# 设计验收与例外登记

本文件只记录跨页面的验收要求与设计门禁例外，不维护逐页“已完成”状态或过期测试数量。历史 #31/#58/#102 的实施证据保留在 [原始验收矩阵](https://github.com/zhaoyongze123/wechat-miniapp-menu-agent/blob/03fbaa628795285613cd3cb80c1f385515b1220d/docs/design-system/acceptance-matrix.md)，不代表当前版本已验收。

## 验收口径

- 按改动范围检查真实用户任务、权限、数据范围及失败恢复；不要只看截图或组件存在。
- 新增或修改公共组件核对适用状态、键盘操作、窄容器与长内容；复用已有 Storybook、Vitest、Playwright 证据。
- 设计门禁以 [check-design-system.mjs](../../app/web-react/scripts/check-design-system.mjs) 为准，按文件、规则、原因登记例外，禁止整目录放行。
- 产品业务验收见 [功能与任务验收](../product/acceptance.md)，工程门禁见 [工程规范](../governance/engineering-standards.md)。测试结果与现场验收以对应 PR/Release 为准。

## 已知例外

1. 表格“筛选/页码记忆”依赖 URL 查询参数，刷新保留；跨设备或跨角色各自独立。未额外引入本地缓存。
2. 设备搜索未新增：当前已配对设备数量少，避免增加低价值控件；设备数增长后再按需补充。
3. 视觉回归以 Storybook 布局断言与真实浏览器关键路径检查为主，不做全站逐像素基线。
4. `AnnotationCanvas` 的标注框颜色为业务语义色（建议/编辑/只读），需覆盖任意门店截图，登记在 `scripts/check-design-system.mjs` 白名单中；新增白名单必须同时说明文件、规则与原因。
5. `UnsavedChangesProvider` 为导航守卫基础设施而非可视组件，由路由守卫相关测试覆盖，不单独提供 Storybook 实例。
