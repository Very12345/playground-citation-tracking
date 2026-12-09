# 本地 A/B 评测（自建案例，非官方结果）

> 官方评测由平台运行，本文件记录**本地**为迭代做的对照实验，不代表平台分数。

## 设置

- 条件 A（baseline）：同一工作目录，**不装技能**，模型只能靠通用能力。
- 条件 B（with-skill）：同一工作目录，技能装入 `.dsh/skills/weekly-skill/`，进入原生技能目录。
- 两条件的 `TASK.md`、`case.json`、`materials/` 逐字节相同；唯一差异是技能目录存在与否。
- 模型与预算相同（同一会话模型、每轮同样的工具预算）。

DSH 以"cwd 最近的 `.git` 祖先（没有则 cwd 自身）"为 project root 扫描 `.dsh/skills`，因此每个 run 目录天然成为独立条件，无需改全局配置。

## 案例

| 案例 | 性质 | 考察 |
|-|-|-|
| `real-peerj` | 真实 Crossref + Europe PMC 快照 | 真实命中、跨库去重 |
| `deep-peerj` | 同上，另加 2 篇被引论文各自的参考文献 | 二层分支 |
| `reg-reversed` | 在真实图上注入 3 条"参考文献反过来引用种子"的伪造边 | 无证据/矛盾边是否被识别 |

规模：3 案例 × 2 条件 × 2 次 = 12 次运行。

## 已观测事实（客观量，`tools/collect_eval.py`）

以最近一次完整采集为准：

| 指标 | baseline | with-skill |
|-|-|-|
| 产出 `result.json` 的 run 数 | 6 / 6 | 待齐 |
| 通过 `case.json` 契约校验 | 6 / 6 | 待齐 |
| 边总数 | 692 | 待齐 |
| 带 `evidence` 定位的边占比 | 100% | 100% |

两点值得记下来：

1. **契约本身不是壁垒**。两条件都能按 `output_contract` 出件，说明"字段齐全"不构成增益来源；增益必须来自关系的正确性、层级与证据质量。
2. **baseline 也会自建管线**。一次 with-skill 运行里模型没用技能而自写了 `_build.py`，其 `forward[*].year` 输出成字符串导致契约校验失败（13 处类型错误）。这条直接推动了技能 `description` 加英文关键词、并在 SKILL.md 开头写明"先跑现成管线，不要从零重写"。

## 质量差异（人工抽查）

`reg-reversed` 上：with-skill 的运行在 `uncertainty` 里明确写出 "3 edge(s) carry contradictory direction claims; both sources are recorded"，并保留双方证据；同时 `coverage.missing` 抓到 "Europe PMC CITES query reported hitCount=17 but 13 record(s) were retained"（注入导致的虚假膨胀）。baseline 未做方向冲突判定。

`deep-peerj` 上：v0.1.x 把二层参考文献一律算成种子的直接后向（后向虚增到 185），baseline 反而把二跳标成 `lateral` 分开了。这暴露了方向语义错误，已在 v0.2.0 修复：二层边挂到被引论文名下，`coverage.by_depth` 分别记账。

## 盲评

由不知道条件标签的评审代理按 `eval/JUDGE.md` 三项各 0–5 打分：真实命中、有用二层、无证据边。结果汇总在 `eval/results/`。

## 盲评第一轮结果（诚实记录：未显示增益）

盲评代理不知道条件标签，三项各 0–5，满分 15/案例：

| 案例 | baseline | with-skill（被评版本） |
|-|-|-|
| real-peerj | 15 | 15 |
| deep-peerj | 15 | 14 |
| reg-reversed | 15 | 13 |
| 合计 | **45** | **42** |

**这一轮 with-skill 没有赢，而且落后。** 原因不是对照不公，而是被评的运行使用的是 v0.1.4 / v0.1.7，评审指出的每一条扣分项恰好都是之后修复的缺陷：

| 评审原话 | 对应缺陷 | 修复版本 |
|-|-|-|
| "把二跳塞进 backward" | 二层参考文献被算成种子的直接后向 | v0.2.0（按 parent 建边） |
| "4 条 Europe PMC 记录重复算作独立节点" | 跨库同名未合并（作者字段一个存姓、一个存姓+首字母） | v0.1.5（前缀匹配 + 去重音） |
| "Crossref 被引计数误写为 64" | 二层文件覆盖了种子的上游计数 | v0.2.2（计数只认种子记录） |
| "3 条未与 DOI 条目合并的 EPMC 重复节点" | 同上，跨库合并 | v0.1.5 |

结论：本地 A/B 目前只证明"旧版本会被 rubric 扣分"，还不能证明"新版本有增益"。2026-12-10 04:00 提交的版本（v0.3.0）已包含上表全部修复，第二轮必须在同一批案例上用 v0.3.0 重跑 with-skill 条件再评，才谈得上增益证据。

## 盲评第二轮（v0.3.1）：差距更大，但仍未赢

| 案例 | baseline | with-skill（v0.3.1） |
|-|-|-|
| real-peerj | 15 | 14 |
| deep-peerj | 15 | 11 |
| reg-reversed | 14 | 13 |
| 合计 | **44** | **38** |

评审给出的扣分点，逐条对应到具体缺陷与修复版本：

| 评审原话（摘要） | 缺陷 | 修复 |
|-|-|-|
| "5 组重复未披露：epmc:MED:20944687 与 doi:10.1038/467753a 同名" | Crossref 记录没有作者字段时，合并被跳过 | v0.5.0：作者缺失视为不矛盾，仍按题名+年份合并，并标 `merged_weak` |
| "宣称 73 unique 却含重复，未披露" | 合并失败且没有对外暴露冲突 | v0.5.0：`identity.title_collisions` 逐组列出所有同题簇 |
| "漏 3 条二跳记录，把材料条数写成 26/73（实为 28/74）" | 软上限被当成真实截断 | v0.4.1：`truncated=0` + `beyond_soft_limit` 记账 |
| "二跳作品未进入任何候选数组，只有边上有标识" | 二层节点只在边表里 | v0.5.0：二层作品进入 `related`，`why` 写明父文献 |
| "A 的 direction 标为 lateral" | 二层边方向语义不清 | v0.5.0：边保持 `backward`（相对父文献），报告单列二跳一节 |

baseline 在这些案例上稳定拿满分，说明**自建案例对通用 Agent 偏友好**（材料是结构化 JSON、契约明确）。这条结论本身很重要：它意味着本地 A/B 不能替代官方评测，只能用来暴露具体缺陷。
