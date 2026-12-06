# 页面方法库数据约定 v1

`catalog.json` 是库入口，与项目知识留在本地，格式规范仍以 dtb-ppt-spec 为准。每个记录代表可调整的内容区结构，不代表一个新品牌母版。

```text
catalog.json       schema_version、version、sources[]、patterns[]、feedback[]
assets/            去品牌化 SVG 结构图，可按槽位重建原生 Shape
index.html         从同一 catalog 生成的可筛选目录
方法说明.md        原稿叙事、展现方法、DTB应用和已知限制
```

## 来源 sources[]

每份资料保留 `id`、`path`、`sha256`、`page_count`、`kind`（pdf/pptx）、`title`、`coverage`（索引/巡览/放大范围）。`visual_pages` 只记实际看过的页，页码均为文件顺序从 1 开始，不混用印刷页码。原稿片段仅放用户本地派生目录，不并入规范仓库。

## 方法 patterns[]

必需：`id`（稳定，勿按本轮顺序重编号）、`name`、`version`、`status`、`logic`（主关系，可支持多个）、`evidence`、`capacity`（主对象 min/max）、`requires`（结构条件的布尔映射）、`source_refs`（来源 ID + 页码）、`structure`、`read_order`、`use_when`、`avoid_when`、`slots`、`asset`。

- `slots[].id / role / box`：版位语义及归一化 `[x,y,w,h]`，坐标为当前内容区的百分比 0–100。不把此处百分比当作绝对像素，按现行规范版心转换。槽位可明确包含容器和子元素，不因此判重叠；文字不得越出容器。
- `capacity`：表示主阶段/比较对象/并列支柱的容量，不是全部 shape 数。容量为布局建议，超出后需要结构适配，不应强凑对象数。
- `requires`：如 `comparable`、`strict_population`、`additive`、`has_sequence`、`has_time_axis`、`has_roles`、`has_prototype`。仅有文字提到“流程”不证明 `has_sequence=true`。
- `capabilities`：`high_fidelity_prototype` 表示可承载完整原型主视觉，`native_rebuild` 表示可按槽位重建原生元素。判断卡指定高保真或可编辑时参与硬筛选。结构图本身不等于已完成高保真原型，最终须制作并渲染复核。`has_prototype` 可指已有原型或明确要求构建原型，不能仅因出现“系统”就设为真。
- `asset`：本库相对路径的 SVG 结构图，必须存在且不能越出库目录。结构图可以编辑，但不是从 PDF 提取的原生 PPT 组件。制作时优先重建原生文本、表格、图表与连接线。
- `source_refs`：`source_id`、`pages`（1 起）、`derivation`。`reference` 至少有一个实际视觉复核页，且需解释从原页抽出哪种关系。迁移适配稿写清是派生，不能冒称原文同主题。
- `confirmation`：仅 `confirmed` 必需，含 `scope: reusable_structure`、`actor: user`、日期、用户原话或可核对的会话/页指引。一次业务数字确认不能当布局确认。
- 可选：`variations`、`dtb_fit`、`limitations`、`supersedes`。新版本另存相应快照或版本记录，历史确认与反馈不随覆盖丢失。

## 回流去重与版本

同文件 SHA 不重复登记；同结构以逻辑任务、阅读顺序和槽位关系人工判重，文件名或颜色变化不新建方法。新增来源补到现有方法；槽位容量等兼容变化升补丁号，逻辑/阅读顺序改变升小版本并保留旧快照。

`feedback[]` 至少记 `pattern_id`、`pattern_version`、`page_ref`、`type`、`comment`、`scope`、`action` 和 `date`。`scope` 明确是内容、版式或可复用结构；只有用户明确授权复用，才登记 `confirmed`。无反馈就是未确认，不用模拟数据伪造使用效果。

安全回退：资料不全时仍可输出一般结构方案，但将来源/视觉状态如实标为候选；库验证失败则不使用错误记录，回退规范基础组件，报告缺口。库不承载业务政策审核结论。
