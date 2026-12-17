# dtb-ppt-spec

PPT 输出规范与**默认模板**的**唯一真源**。

> **默认模板**：`assets/company-template.pptx`（即《公司模板.pptx》）。
> 之后所有 PPT 输出都从它起稿，用户未特别指定模板时不需要再问。

- 仓库：`jiney87/dtb-ppt-spec`（Private）
- 当前版本：见 `manifest.json` 的 `version`
- 规范正文：`references/ppt-format-spec.md`
- 各设备上的 SKILL 只是本地缓存，靠 `manifest.json` 的版本号与 sha256 判断是否落后

## v2.6 制作流程

从 [制作流程](references/workflow.md) 选择步骤。完整制作沿用 [页面判断卡](references/page-selection.md)，新增 [逐页预检](references/workflow/check.md)。选版命令仍可直接使用旧卡。预检只核对已声明条件，不读取图片像素，也不批准最终交付。

```bash
python3 scripts/preflight.py references/workflow/example.json
python3 scripts/preflight.py references/workflow/example.json --stage text
python3 -B tests/test_workflow.py
```

## 仓库结构

```
manifest.json                    版本清单（version / released_at / files[].sha256 / dest）
bootstrap.sh                     新设备一行自举安装（不需要项目目录）
install.sh                       从本地副本安装（项目 iCloud 已同步时用）
publish_rules.py                 发布工具：验证已提交内容并推送 main
assets/
  company-template.pptx          默认模板本体（1.5MB，二进制，受 sha256 管理）
skill/
  SKILL.md                       技能定义（含「强制首步：核对规则版本」）
references/
  ppt-format-spec.md             规范正文（人读 + Agent 读）
  changelog.md                   版本变更记录
scripts/
  sync_rules.py                  版本同步器（--check / --update / --status）
  new_deck.py                    从默认模板生成新稿骨架
  ppt_format_check.py            合规自检（只读）
  apply_format.py                格式调整（默认干跑）
```

`manifest.json` 里 `files[]` 只登记**运行时文件**（`skill/`、`references/`、`scripts/`、`assets/`）；
`README.md`、`bootstrap.sh`、`install.sh`、`publish_rules.py` 属于仓库自身工具，不进清单。
条目中的 `dest` 表示客户端落点：`skill/SKILL.md` → 本地根目录 `SKILL.md`。

## 版本规则

| 变更 | 版本位 | 例子 |
|---|---|---|
| 改错别字、补案例、润色措辞 | PATCH | 1.0.0 → 1.0.1 |
| 新增规则项、调整阈值/色值 | MINOR | 1.0.1 → 1.1.0 |
| 不兼容重写（如三档字号改四档） | MAJOR | 1.1.0 → 2.0.0 |

## 发布一次新版本

更新运行文件与变更记录。先运行 `python3 scripts/validate_release.py --skip-manifest`，再更新清单版本、日期、文件列表、大小和 SHA-256。用 `python3 scripts/validate_release.py` 全量验收，审核差异后将内容与清单一起提交。确认有发布授权并核对 main 的远端基线后快进推送。仓库内的 publish_rules.py 会直接验证并推送 main，不支持只检查或自动升版参数。

## 新设备安装

Token 只需配一次（fine-grained 勾 `Contents: Read`；classic 勾 `repo`）：

```bash
mkdir -p ~/.workbuddy/.secrets
printf '%s' '你的token' > ~/.workbuddy/.secrets/github_token
chmod 600 ~/.workbuddy/.secrets/github_token
```

装技能，两条路二选一：

```bash
# A. 本机有项目目录（iCloud 已同步）
cd 工具/dtb-ppt-spec && bash install.sh

# B. 本机没有项目目录：从 GitHub 自举
TOKEN=$(cat ~/.workbuddy/.secrets/github_token)
curl -s -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.github.raw" \
  "https://api.github.com/repos/jiney87/dtb-ppt-spec/contents/bootstrap.sh?ref=main" | bash
```

安装后技能位于 `~/.workbuddy/skills/dtb-ppt-spec/`，**重开一个 WorkBuddy 会话**才会加载。

## 客户端同步

每次调用技能时由 Agent 执行，不需要人记：

```bash
SK="$HOME/.workbuddy/skills/dtb-ppt-spec"
python3 "$SK/scripts/sync_rules.py" --check    # 1 次请求，比对版本 + 逐文件 sha256
python3 "$SK/scripts/sync_rules.py" --update   # 落后则下载，校验 sha256，备份旧版到 .backup/<ver>/
python3 "$SK/scripts/sync_rules.py" --status    # 本地版本、文件指纹、是否被手工改过
```

输出状态：`latest` / `outdated` / `updated` / `offline` / `unauthorized`。
Token 来源优先级：`GITHUB_TOKEN`、`GH_TOKEN`、`DTB_SPEC_TOKEN` 环境变量 →
`~/.workbuddy/.secrets/github_token` → `~/.workbuddy/.github_token`。

私有仓库只能走 `api.github.com`（本机 `raw.githubusercontent.com` 被拦）。同步器取文件时：
`/contents/` 正常返回 base64；**超过 1MB 的文件该接口不返回 content**，自动回退到
`/git/blobs/{sha}` 取原文——模板（5.8MB）就走这条路径。

## 注意

- 规则改动**只能**在仓库改，不要直接改某台设备上的缓存文件——会被下次同步覆盖。
- `scripts/apply_format.py` 默认干跑，`--apply` 才写文件，且永远输出到新文件。
- 规范以「先实测、后裁决」为原则：每条规则都要能对应到基准文件的实测数据。
