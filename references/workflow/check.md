# 逐页预检

[合成输入](example.json) 展示如何在原 page-plan.json 每页添加 revision、text、images、layout。预检不修改文件。独立支线只需 pages 数组里的 page_id、正整数 revision 和相应支线对象。每个支线对象内部也必须携带相同的 revision。例如页面为 revision=2，text.revision 也须为 2，供汇合时比对。完整选版仍由原 page_library.py 校验基础字段并另记 selection。布局支线同时读取原页面的 conditions，选中图形与方法库共用这份条件。

在已安装的 Skill 根目录运行。Codex 使用适配入口指定的 rules 目录。--stage 可取 text、images、layout，省略则检查三项。

```sh
python3 -B scripts/preflight.py references/workflow/example.json --stage text
python3 -B scripts/preflight.py references/workflow/example.json
```

- 文案 edits 逐句列 source、before、after、mode（locked 逐字或 condense 精炼）、keep（原文锁定短语数组）。保留词可明确为空。对常见限定词、数字与常见单位按项比对，允许换序，“计划”改为“拟”、单位移入表头或经核实的换算也会提示复查。改写和新计算单独做来源核验。不能发现同数值换了所属对象等语义错误。
- 图片 items 示例为 `[{"source":"图1","role":"evidence","purpose":"核对货架","preserve":"完整现场及日期","actions":["original","callout"]}]`。evidence 只允许 original、callout、detail、redact，product 可增加 cutout，diagram 可增加 native，illustration 可增加 generate、retouch、cutout。生成图要 labelled 为 true。无图用空数组和 skip_reason。脚本不读取像素或验证来源真实性。
- 版面 options 含 id、order、zones、forms。写 choice、reason、fallback，单方案另写 single_reason。仅检查选中项。forms 及其必需的真值条件为 bars(comparable,zero_baseline)、line(time_order)、funnel(nested)、flow(ordered)、matrix（仅指分层象限图，要求 two_axes、thresholds，普通职责表用 table）、waterfall(additive,exclusive)、composition(exclusive,complete)。table、parallel、annotated、statement 无脚本关系门槛。缺失条件不能填真，未覆盖形式转复核。
- 退出码 0 仅指本次规则未报警，1 返回具体页和责任步骤，2 表示输入无法读取或根结构错误。先核证据再修改。误报写明依据与复核人，保留原告警。禁止删限制词或伪造条件来消除告警。成稿终验另按 [复核](review.md) 执行。
