# 上游规范索引

核对日期：2026-11-24。只记录已核对的来源、版本与采用范围；上游文档更新不自动改变生产 UI。

## 代码依赖

实际依赖声明及锁定版本以 [package.json](../../app/web-react/package.json) 和 [package-lock.json](../../app/web-react/package-lock.json) 为准，不重复记录版本表。

## 设计模式来源

| 来源 | 角色 | 采用范围 | 不采用 |
| --- | --- | --- | --- |
| [OpenAI Apps SDK UI](https://github.com/openai/apps-sdk-ui) · [文档](https://openai.github.io/apps-sdk-ui/) | 唯一视觉与基础组件标准 | 语义 Token、字阶、颜色、间距、圆角、官方控件 | 自定义色板、第三方主题、替换官方组件 |
| [AWS Cloudscape patterns](https://cloudscape.design/patterns/) · [demos](https://github.com/cloudscape-design/demos) | L4 主参考 | 资源列表/详情、筛选与选择、页面布局、操作位置、加载/空/错状态、设置与运维 | Cloudscape 组件、CSS 与主题 |
| [Ant Design Table](https://ant.design/components/table-cn/) · [设计规范](https://ant.design/docs/spec/introduce-cn/) | L3 能力参考 | 列宽、固定列、省略与完整查看、分页、筛选、表单、弹窗、抽屉边界行为 | Ant Design 组件、Token 或样式 |
| [IBM Carbon patterns](https://www.carbondesignsystem.com/building-blocks/core/patterns/overview) · [Carbon](https://github.com/carbon-design-system/carbon) · [IBM Products](https://github.com/carbon-design-system/ibm-products) | L4 专项补充 | 复杂表单、危险操作、弹窗选择、反馈、可访问性、多步任务 | Carbon 组件与样式；已归档的 carbon-website 不作实时规范 |
| [PatternFly](https://www.patternfly.org/) | 仅设备运维补充 | 当前三者未覆盖的设备/运维形态 | 作为平级规则或引入组件 |

外部资料不可达时，以本目录已核验的精简规则与固定出处继续开发，不阻塞交付。

具体采用规则见 [页面模式](page-patterns.md) 与 [组件契约](component-contracts.md)，不重复列举。

## 必要差异与例外

- 不引入 Ant Design / Carbon / Cloudscape 运行时依赖或额外主题；相关能力均在 `src/components` 内用 OpenAI 控件与 Token 实现。
- Storybook 使用 devDependency，不进入 `vite build` 产物与安装包；组件故事使用合成数据。
- 视觉回归以稳定 DOM/布局断言和小范围截图基线为主，不做全站逐像素比较。
- 远程控制页为受限路由，只消费既有授权接口；设计模式适配不得扩大接口权限。
