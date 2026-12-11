---
name: weekly-skill
description: >-
  引文追踪与关联文献发现：从种子论文出发做方向感知的前向/后向引用扩展，每条边给出可回指的
  来源与层级；区分直接引用、共被引、文献耦合与二跳间接关系；合并预印本/会议版/期刊版并保留
  合并证据，识别同名不同文；交付前逐条审核每个论断是否真的成立。
  触发词：引文追踪、引用追踪、参考文献溯源、施引文献、被引文献、共被引、文献耦合、关联文献、
  平行工作、引用网络、证据路径、逐跳出处、文献去重、身份合并、版本合并、同名不同文、
  citation tracking、citation graph、forward/backward citation、co-citation、
  bibliographic coupling、reference graph、seed paper、related work discovery。
  不负责：普通关键词检索、全文精读、引文内容理解、文献科学正确性判断、未授权抓取。
---

# 引文追踪与关联文献发现

给定一篇**种子论文**与一份引文材料（`/input/case.json` 及 `/input` 下的 json/csv/bib/md/pdf），
沿引用关系把文献集与证据整理出来。核心原则：

> **只用材料里或真实 API 返回的记录；绝不编造文献、引用边、元数据或数据源。**

## 0. 最短路径（照做即可）

```bash
# ① 一条命令跑完：解析 → 扩展 → 出件 → 自检 → 逐条审核
python -B /skills/weekly-skill/scripts/run.py --input /input --work /app/work --output /app/output

# ② 读这三个文件确认交付：
#    /app/output/result.json        契约字段与 status（success / partial / failed）
#    /app/output/coverage.json      五个方向的覆盖登记：checked_findings / checked_no_issue / no_data / not_built
#    /app/output/audit_report.json  七项逐条审核；summary.failed 里的每一项都要处置

# ③ 只补真实缺口：材料里确实存在、脚本未识别的字段可以手工补进 result.json 的对应字段；
#    缺的文献一律写进 uncertainty 与 coverage.missing，不要凭记忆补条目。
```

**`run.py` 的退出码恒为 0**（只有输入目录不存在才是 2）——判据看 `result.json` 的 `status` 与
`audit_report.json` 的 `summary.failed`，不要用退出码判断成败。脚本纯标准库、幂等、单案例秒级；
即使中途失败也会写出**契约形状的 `result.json`** 骨架并在 `uncertainty` 里说明原因。

需要单独重跑某一阶段时才逐个调用：

```bash
S=/skills/weekly-skill/scripts
python -B $S/ingest.py --input /input --work /app/work --output /app/output   # 解析与种子identity
python -B $S/expand.py --input /input --work /app/work --output /app/output   # 方向归一、建图、扩展、裁剪
python -B $S/emit.py   --input /input --work /app/work --output /app/output   # 按 output_contract 出件
python -B $S/selfcheck.py --input /input --work /app/work --output /app/output # 契约与格式符合性
python -B $S/audit.py  --input /input --work /app/work --output /app/output    # 逐条审核每个论断
```

## 0.1 何时用 / 何时不用

| 用 | 不用 |
|-|-|
| 给了种子论文，要找它的方法/数据出处（后向）与后续改进/质疑（前向） | 只有主题词、没有种子（用关键词检索类做法） |
| 要给出"谁引用谁"的边表且每条可回指来源 | 要读全文或解读引文语境 |
| 要合并同一工作的预印本/会议版/期刊版 | 要抓取未授权全文 |
| 要区分"直接引用"与"仅方法关联" | 要判断文献的科学结论是否正确 |

## 0.2 交付会自述

`result.json` 不只放数据，还放**这次交付自己怎么判的**（契约宽松时直接写进 `result.json`；
严格契约下写进同名独立文件，任何情况都能读到）：

| 块 | 内容 |
|-|-|
| `checks` | Q1–Q8 逐条自检：种子可核验、每条边有来源与定位、方向明确、不引入输入外记录、合并只标记不删除且留证据、路径逐跳可解释、缺口已声明、角色判定带依据 |
| `metrics` | 论文数/带定位数、边数（后向/前向/横向）、可达节点、最大深度、重复组、路径数、被裁数量 |
| `evidence` | 方向策略、去重策略、不补造声明、角色策略，以及 3 条样例边 |
| `shortlist` | 按角色优先级排序的前 10 条边（`method_origin`/`dataset_origin`/`critique`/`improvement` 优先） |
| `contract` | 本次契约形状、每个字段映射到哪、哪些是自动补空 |

对应独立文件：`checks.json` / `metrics.json` / `evidence_policy.json`。

## 0.3 契约自适应（8 种形状都吃）

`case.json` 的 `output_contract` 形状不可预知，`emit.py` 先归一化再出件：

| 形状 | 处理 |
|-|-|
| JSON-Schema `{properties:{...}, required:[...]}` | 直接按 schema 出件 |
| `{required:[...]}`（无 properties） | 字段名取自 required，类型取默认 |
| `{fields:{名:说明}}` / `{required_fields:[...]}` / `{output_fields:[...]}` | 取出字段名，标记 `_meta.contract_shape_derived` |
| 裸映射 `{字段:说明}` | 视为字段表 |
| 纯列表 `["case_id", ...]` | 视为字段名列表 |
| 字段别名（`id`/`references`/`citations`/`related_works`/`notes` 等） | 映射到本流程的规范字段 |

没产出的字段填**类型正确的空值**并记入 `audit.json` 的 `gaps`；`_meta.auto_filled` 列出本次自动补齐的字段，
方便人工优先复核。**契约形状不合法时不放弃**：按 `references/CONTRACT.md` 的保底结构出件并在 `uncertainty` 声明。

## 0.4 输入自适应

`ingest.py` 按形状识别材料，不按文件名猜：Crossref work、Europe PMC references / results、
摘要包、BibTeX/RIS/CSV 边表、PDF 参考文献。识别不了的文件记进 `unparsed` 并写进 `uncertainty`，
**不猜内容**。`case.json` 的 `output_contract` 支持对象式与列表式两种形状；两种都缺失时按
`references/CONTRACT.md` 的保底结构出件并声明。

种子身份来自 `case.json` 的 `seed`；对不上时保留候选与冲突（`seed_candidates`），
不自己造一个种子。

## 0.3 每条边都带"它是干什么的"

`expand.py` 给每条边打一个角色标签，依据只有两处：**种子自己摘要里的措辞**，和**施引方摘要里的声明句**。
不按年份、不按引用量、不按题名相似度。

| 角色 | 判据 |
|-|-|
| `method_origin` | 种子方法句里出现的方法/软件名，在被引作品的题名或摘要里同名命中 |
| `dataset_origin` | 同上，但命中的是种子数据句里的数据集名 |
| `prior_work` | 种子引用它，但没有名字命中 |
| `improvement` | 施引方摘要出现"we extend / we reproduce / we improve"这类施事表述 |
| `critique` | 施引方摘要是否定结论、无法复现或明确反驳 |
| `application` | 施引但没有上述声明 |
| `other` | 非种子两端的横向关系 |

角色与 `role_basis`（命中名或原句）都写进 `edges.csv` 与 `graph.json` 的 `coverage.edge_roles`，
逐条可复核。**没有摘要就不给 `method_origin`/`critique`，只给 `prior_work`/`application` 并说明原因。**

## 1. 铁律

1. **不补造**。没有记录就说没有记录，不生成 DOI、题名、年份、引用关系。查不到与不存在是两件事。
2. **方向必须可回指**。"A 引用 B" 只能来自材料里的某条具体记录；结果里每条边都带 `evidence` 定位（文件#JSON指针 或 页码）。方向不确定时标冲突，不选边站。
3. **关联不是引用**。没有直接引用关系的相关工作，只能进 `related`，并且必须给出**具体共同证据**（共同参考文献、共享数据/任务、作者-机构关联）。**禁止**把 `method_related` 写成 `cites` 边。
4. **种子歧义先存证**。同一题名对应多个 DOI、或多个记录互相矛盾时，把候选连置信度和冲突类型一起保留，选一个作主并说明理由，**不要**静默合并。
5. **跨库证据不足先标疑似**。两个记录题名相同但 DOI 不同、年份或作者不一致时，标 `suspected_duplicate` 并列出冲突字段，不当作已确认合并。
6. **上限诚实**。层数、每层条数、被截断的数量都要写进 `coverage`。

## 2. 管线（四步，按 NEXT 推进）

每条命令只输出一行 `STATUS=... NEXT=...`。**照抄 NEXT 里的命令继续**，不要自己拼参数。

```bash
# ① 读入并解决种子身份
python -B /skills/weekly-skill/scripts/ingest.py --input /input --work /app/work --output /app/output
# ② 归一方向、合并身份、建图（默认 2 层；材料只有一层时自动停在 1 层并说明原因）
python -B /skills/weekly-skill/scripts/expand.py --input /input --work /app/work --output /app/output
# ③ 严格按 output_contract 出 result.json 与 REPORT.md
python -B /skills/weekly-skill/scripts/emit.py --input /input --work /app/work --output /app/output
# ④ 独立复核（0=通过，2=有告警，1=失败）
python -B /skills/weekly-skill/scripts/selfcheck.py --input /input --work /app/work --output /app/output
```

`STATUS` 取值：`ok` / `partial` / `error`。`partial` 不等于失败——它表示"已交付 + 已知缺口"，缺口在 `CODE` 与 `HINT` 里。

## 3. 做对的三条判断

**种子身份**：`ingest.py` 会输出 `seed_candidates`。只有一个高置信候选才算干净；出现 `same_title_different_doi` 等冲突时，在 `uncertainty` 里说明为何选它，并把其余候选留在 `seed_candidates`。

**一跳前向/后向**：后向是"种子引用了谁"，前向是"谁引用了种子"。二者不可互换。若某源只给被引列表不给方向，必须标 `direction_verified: false`，不得当成前向。

**PDF 材料**：种子只给 PDF 时，`ingest.py` 会调用 `scripts/pdfrefs.py` 抽取参考文献区并逐条给出 `文件#ref[n]` 定位。抽不出文字就记 `unparsed`，**不要**根据文件名或题名猜测内容。

**第二层**：`expand.py` 用真实边做 BFS 得出实际层数：材料里有被引论文的参考文献记录就走到 2 层，没有就如实写 `depth: reached=1` 并说明缺哪一层——**不要**用题名相似硬凑中间节点。`coverage.by_depth` 给出每层节点数，`dropped_edges` 记录因超过 `--depth` 被剪掉的边。注意：二层参考文献属于**被引论文的**参考文献，不能算作种子的直接后向。

## 4. 出件规则（契约优先）

`emit.py` 从 `case.json` 读契约并按其出件，规则：

- 契约字段**逐字保留**：名称、层级、类型、枚举、必填性都不改。
- `additionalProperties: false` 时，**不得**添加任何契约外字段；补充信息写进契约允许的槽位（`uncertainty`/`errors`/`notes`），没有槽位就写进 `REPORT.md`。
- 契约要求的字段本流程没有产出时，填**类型正确的空值**并在 `audit.json` 的 `gaps` 里记录，不省略、不改型。
- `uncertainty` 必须非空且诚实：覆盖缺口、方向冲突、疑似重复、未解析材料都写进去。
- 写完 `selfcheck.py` 会独立复核；退出码 2 表示有告警，逐条处理或写进 `uncertainty`。

交付物：`/app/output/result.json`（契约）、`REPORT.md`（人读，含分类计数表）、`edges.csv`、`nodes.csv`、`paths.json`（逐跳路径）、`coverage.json`、`audit.json`、`performance.json`（各阶段耗时）。

## 4.5 逐条审核（第 ⑤ 步）

`audit.py` 不问"格式对不对"，只问"这句话是不是真的"，逐条给出通过/失败：

| 检查 | 失败意味着 |
|-|-|
| `hops_in_edge_table` | 交付的某条路径在最终边表里找不到对应边 |
| `direction_from_endpoints` | 方向不是由端点决定，而是猜的 |
| `related_states_evidence` | 某条关联没有写出具体共同证据 |
| `no_invented_dois` | 交付里出现了材料中没有的 DOI |
| `merges_have_evidence` | 合并没有留证据 |
| `depth_respected` | 限深之后仍有更深的路径 |
| `missing_coverage_stated` | 某个方向为空却没有声明缺口 |

任何一项失败 → `STATUS=partial` 并写进 `audit_report.json`。
**失败项要修数据，不要改检查**；确实无法修的，写进 `uncertainty` 说明原因。

## 4.6 常见逻辑陷阱

判断依据只有材料里的记录；引用量、年份、题名相似度都不是依据。
完整对照表（12 组"错误做法 / 为什么错 / 正确做法 / 需要什么证据"，全部来自真实运行）：

→ 读 `references/PITFALLS.md`

最容易犯的三条，先记住：

1. **题名相似 ≠ 同一篇**：回复、勘误、评论故意复用题名，是另一份文档，不得合并。
2. **共被引 / 文献耦合 ≠ 引用**：只能进 `related` 并写明共同证据，不得画成引用边。
3. **引用量高 ≠ 相关**：排序只看证据强度；上游计数只用来描述覆盖缺口。

出件前逐条自问：这一跳的出处能否解释**这一跳为什么存在**？这条关联的共同证据是什么？
这个数字是"记录里写的"还是"我推的"？

## 5. 异常处理

| CODE | 含义 | 动作 |
|-|-|-|
| `NO_INPUT` | 找不到 `case.json` 或材料文件 | 先 `ls /input` 确认实际文件名。`case.json` 缺失时流程**不会空手退出**：按默认结构出件并在 `uncertainty` 声明契约未知；材料也缺失才真正无法出件 |
| `SEED_UNRESOLVED` | 声明的种子与材料都不匹配 | 在 `seed_candidates` 保留最佳候选 + 冲突；只有整份材料是 PDF 且首页无 DOI 时，才用文件名作图的根节点并标 `resolved=false`，其余情况不要自己造种子 |
| `CONTRACT_MISSING` | `case.json` 无可用契约 | 按 `references/CONTRACT.md` 的保底结构出件，`status=partial` 并在 `uncertainty` 声明 |
| `PARSE_PARTIAL` | 部分材料无法解析 | 继续用能解析的部分，`unparsed` 列表写进 `uncertainty` |
| `DIRECTION_CONFLICT` | 同一对论文被两个方向同时主张 | 保留双方证据，`direction_verified=false`，在 `uncertainty` 点名；不得静默二选一 |
| `EDGES_DROPPED` | 有自环/重复边被丢弃 | 丢弃原因已记录在 `graph.json.dropped_edges`，无需人工干预，仅在报告里说明 |
| `DEPTH_LIMITED` | 请求的层数超出材料覆盖 | 写明 `requested` 与 `reached`，并说明缺哪一层记录 |
| `NO_GRAPH` | 跳过了前置步骤 | 回退执行 `ingest.py` → `expand.py` |

缺失记录的三种情形要分开写：**上游计数大于可获取条数**（覆盖不足）、**该方向完全没有记录**（可能是源盲区）、**材料里确实没有**（无可拓展）。

## 6. 上下文与预算纪律

- 预算：单案例约 900 秒 / 64 次模型请求。**脚本调用不消耗模型请求，读取大文件才消耗上下文**。
- 不要把整张边表打印进上下文：>30 行一律写文件，用 `edges.csv` 的行数代替内容。
- 单次读取超过 200 行的文件必须用 `offset/limit`。
- **子代理默认不用**。仅当材料节点 >60 且需要按分支并行分诊、或存在 ≥2 份互不依赖的大材料时，最多委派 1 个；委派只回 JSON，禁止写 `/app/output`。已用掉 40 次请求后禁止委派。
- 需要人工判断的是**高价值路径与边界**（哪条链值得跟进、哪些证据不足以支撑结论）；去重、校验、格式一律交给脚本。

## 7. 资源（按需读，不要一次全读）

| 触发条件 | 读哪份 |
|-|-|
| 契约字段缺失或类型不明 | `references/CONTRACT.md` |
| 同名不同文、预印本与正式版并存 | `references/IDENTITY.md` |
| 前向为空、某源只给被引不给施引、要决定停在几层 | `references/STOPPING.md` |
| 退出码非 0 或 `STATUS=partial` | `references/TROUBLESHOOTING.md` |
| 需要向人解释边表字段 | `references/GRAPH_MODEL.md` |

## 8. 最小调用示例（示意，非真实案例结果）

输入：`/input/case.json`（含 `case_id`、`seed`、`materials`、`output_contract`）+ 材料快照。

```bash
python -B /skills/weekly-skill/scripts/ingest.py --input /input --work /app/work --output /app/output
python -B /skills/weekly-skill/scripts/expand.py --input /input --work /app/work --output /app/output
python -B /skills/weekly-skill/scripts/emit.py   --input /input --work /app/work --output /app/output
python -B /skills/weekly-skill/scripts/selfcheck.py --input /input --work /app/work --output /app/output
```

示意输出（`assets/example/expected_output/`，**均为示例，勿照搬**）：

```
STATUS=ok NEXT=python -B .../expand.py --work /app/work
SUMMARY records=6 backward=3 forward=2 seed_candidates=1 bytes=4808
STATUS=ok NEXT=python -B .../emit.py --work /app/work --output /app/output
SUMMARY nodes=6 edges=5 dropped=0 merged=0
STATUS=ok
SUMMARY keys=10 edges=5
STATUS=ok
SUMMARY errors=0 warnings=0
```

## 9. 依赖与限制

- 依赖：Python 3.8+，**核心逻辑仅用标准库**。PDF 参考文献抽取按 `pdftotext` CLI → `pypdf` → `pdfminer` 的顺序尝试，三者都没有时 PDF 计入 `unparsed`，不影响其余材料。
- **离线优先**：默认只读 `/input` 里的材料，不联网。需要补抓时才用可选在线模式（`references/STOPPING.md` 说明降级规则），失败不影响已交付结果。
- PDF 抽取是**条目级**的：题名/作者可能不完美，带 DOI 的条目才算强证据；无 DOI 条目一律标 `metadata_confidence=low`。
- 不做：全文精读、引文语境解读、文献科学正确性判断、未授权抓取。
- 单个案例的结论只对该案例材料成立；跨案例不复用结论。

## 10. 维护

- 改判定口径：同时改 `scripts/` 与对应 `references/*.md`，用 `assets/testcases/` 三个回归（反向边错置 / 同题多版本 / 缺失前引）复核。
- 新增回归必须标注"合成扰动，非真实案例"。
- 版本 0.7.1（`SKILL.md`、`scripts/`、`references/` 与 `assets/` 同版本）。
