# 异常处置

先看 `STATUS` 的 `CODE`，再按表处理。**不要**在报错时重复同一条命令——先读 `HINT`。

| CODE | 触发点 | 立即动作 | 交付影响 |
|-|-|-|-|
| `NO_INPUT` | `ingest.py` 找不到 `case.json` 或材料 | `ls /input` 确认；检查 `case.json.materials` 里的相对路径是否真实存在 | 无法出件，说明边界 |
| `SEED_UNRESOLVED` | 声明种子与所有记录都不匹配 | 看 `seed_candidates`；若为空，说明种子可能只在 PDF 里，改用题名或 PMID 再试 | `status=partial`，保留候选 |
| `CONTRACT_MISSING` | `case.json` 无契约 | 按 `references/CONTRACT.md` 保底结构出件 | `status=partial` |
| `PARSE_PARTIAL` | 某些材料无法解析 | 读 `graph.json`/`corpus.json` 的 `unparsed`；常见是 PDF 或非 JSON 文本 | 已解析部分照常交付 |
| `DIRECTION_CONFLICT` | 同一对论文被主张两个方向 | 看 `graph.json.conflicts`，两方证据都在；在 `uncertainty` 点名 | `status=partial` |
| `EDGES_DROPPED` | 自环、重复边被丢弃 | 看 `graph.json.dropped_edges`；自环通常是源数据把种子列进自己的参考文献 | 无需处理，报告里提一句 |
| `DEPTH_LIMITED` | 请求层数超过材料覆盖 | 报告 `requested` vs `reached`，说明缺哪层 | `status=partial` |
| `NO_CORPUS` / `NO_GRAPH` | 跳步 | 重跑前置：`ingest.py` → `expand.py` | 无 |
| `CONTRACT_INVALID` | `emit.py` 输出未通过契约校验 | 读 `audit.json.validation_errors`；按第一条修，不要一次改五处 | 阻塞出件 |
| `CONTRACT_GAPS` | 契约字段没有对应产出 | 读 `audit.json.gaps`；能补的补，不能补的进 `uncertainty` | 可交付 |

## selfcheck 退出码

| 码 | 含义 | 动作 |
|-|-|-|
| 0 | 通过 | 交付 |
| 2 | 有告警（缺来源、缺定位、status 与告警不一致） | 逐条处理；无法处理的写进 `uncertainty` 后交付 |
| 1 | 硬失败（JSON 非法、`case_id` 不符、占位符残留、关联边被画成引用边） | **必须修**，不得提交 |

## 常见非错误现象

- **后向 90 条但 Crossref 说 68 条**：Crossref 与 Europe PMC 参考列表口径不同，取并集是正常的；不要裁到一个数。
- **前向 13 条但上游计数 31**：上游含未被本库收录的施引文献，属覆盖不足，写进 `coverage.missing`。
- **同一条边出现在两个源**：合并为一条，`sources` 列出两个源，这是加分项不是重复。
- **种子出现在自己的参考文献里**：源数据噪声，自环已被丢弃并记录。

## 什么时候应该停下来问人

预算将尽（已用 >50 次请求）时：先保证"已产出结果 + `result.json` + 审计"三者一致，再谈扩展。宁可完整标注缺口，也不留含糊结论。
