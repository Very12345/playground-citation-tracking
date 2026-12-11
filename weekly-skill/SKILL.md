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

## 0.2 输入自适应

`ingest.py` 按形状识别材料，不按文件名猜：Crossref work、Europe PMC references / results、
摘要包、BibTeX/RIS/CSV 边表、PDF 参考文献。识别不了的文件记进 `unparsed` 并写进 `uncertainty`，
**不猜内容**。`case.json` 的 `output_contract` 支持对象式与列表式两种形状；两种都缺失时按
`references/CONTRACT.md` 的保底结构出件并声明。

种子身份来自 `case.json` 的 `seed`；对不上时保留候选与冲突（`seed_candidates`），
不自己造一个种子。

## 1. 铁律

1. **不补造**：没有记录就说没有记录，不生成 DOI、题名、年份或引用关系。
2. **方向可回指**：每条边带 `source` 与 `source_locator`；方向不确定时标冲突，不选边站。
3. **关联不是引用**：无直接引用关系的只能进 `related`，且必须给出具体共同证据。
4. **合并留证据**：证据不足标 `suspected_duplicate`，不静默合并、不删除。
5. **缺口要声明**：层数、条数、不可解析材料、空方向都写进 `coverage.missing` 与 `uncertainty`。
6. **交付自述**：`checks` / `metrics` / `evidence` / `shortlist` 随交付一起给出（宽松契约写进 `result.json`，
   严格契约写进同名独立文件）。

## 2. 出件与自检

- 严格按 `case.json` 的 `output_contract` 出件；契约外字段只在契约允许时添加。
- `run.py` 已串起五个阶段；单跑某一阶段时才逐个调用脚本。
- **判据**：`result.json` 的 `status`、`checks.json` 的 `passed/total`、`audit_report.json` 的 `summary.failed`。
  审核失败项要**修数据**，不是改检查；确实修不了就写进 `uncertainty`。

## 3. 异常与资源

| CODE | 含义 | 动作 |
|-|-|-|
| `NO_INPUT` | 找不到 `case.json` 或材料 | 先 `ls /input`；契约缺失按 `references/CONTRACT.md` 保底出件并声明 |
| `SEED_UNRESOLVED` | 种子对不上材料 | 保留候选与冲突，`status=partial`，不自己造种子 |
| `PARSE_PARTIAL` | 部分材料无法解析 | 用能解析的部分，`unparsed` 写进 `uncertainty` |
| `DIRECTION_CONFLICT` | 同一对被两向主张 | 保留双方，`direction_verified=false`，逐条点名 |
| `DEPTH_LIMITED` | 请求层数超出材料 | 写明 `requested` 与 `reached`，不硬凑中间节点 |

| 需要时读 | 文件 |
|-|-|
| 契约字段不明 | `references/CONTRACT.md` |
| 同名不同文、预印本并存 | `references/IDENTITY.md` |
| 要不要继续扩层 | `references/STOPPING.md` |
| 退出码非 0 | `references/TROUBLESHOOTING.md` |
| 边表字段 | `references/GRAPH_MODEL.md` |
| 12 组真实逻辑陷阱对照 | `references/PITFALLS.md` |

## 4. 预算与限制

约 900 秒 / 64 次模型请求；脚本调用不消耗请求。>30 行写文件、用行数代替内容；子代理默认不用。
Python 3.8+，核心逻辑仅标准库；离线优先；不做全文精读、不判科学正确性。

版本 0.9.4（精简入口 + 自述交付）。
