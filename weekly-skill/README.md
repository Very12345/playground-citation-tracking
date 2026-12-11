# 引文追踪与关联文献发现（weekly-skill v0.1.0）

从一篇种子论文出发，沿**后向参考文献**找到方法与数据出处、沿**前向施引文献**找到后续工作，输出**每条边带方向与出处**、**合并带证据**、**缺口如实标注**的文献集。

面向"要能顺着引用关系说清来路"的场景，不替代关键词检索，也不做全文精读。

## 快速开始

```bash
python -B scripts/ingest.py    --input /input --work /app/work --output /app/output
python -B scripts/expand.py    --input /input --work /app/work --output /app/output
python -B scripts/emit.py      --input /input --work /app/work --output /app/output
python -B scripts/selfcheck.py --input /input --work /app/work --output /app/output
```

四个脚本各打印一行 `STATUS=... NEXT=...`，照抄 `NEXT` 继续即可。退出码：`0` 通过、`2` 有告警、`1` 失败。

本地试跑（不需要 `/input`）：

```bash
python -B scripts/ingest.py --input assets/example --work /tmp/ct-work --output /tmp/ct-out
python -B scripts/expand.py --input assets/example --work /tmp/ct-work --output /tmp/ct-out
python -B scripts/emit.py   --input assets/example --work /tmp/ct-work --output /tmp/ct-out
python -B scripts/selfcheck.py --input assets/example --work /tmp/ct-work --output /tmp/ct-out
```

## 输入

`case.json` 至少需要三项：

| 字段 | 说明 |
|-|-|
| `case_id` | 原样写入结果 |
| `seed` | 种子标识：`doi` / `title` / `pmid` 任一或组合 |
| `output_contract` | 输出字段契约（严格 JSON Schema 子集，或字段清单） |
| `materials` | 材料路径列表（相对 `case.json` 所在目录）。缺省时自动扫描 `<input>/` 下的 json/bib/ris/csv/xml |

## 输出

| 文件 | 内容 |
|-|-|
| `result.json` | 按 `output_contract` 出件，**严格模式下列名与层级完全一致** |
| `REPORT.md` | 人读报告：种子、前向/后向清单、关联说明、不确定性 |
| `edges.csv` | 边表：from/to/relation/direction/sources/locators |
| `nodes.csv` | 节点表：work_id/title/year/doi/sources |
| `coverage.json` | 覆盖度与缺口 |
| `audit.json` | 契约字段、校验结果、未填字段与原因 |
| `audit_report.json` | 逐条审核结果：每个论断是否真的成立（见 `references/PITFALLS.md`） |
| `paths.json` | 每个节点到种子的引用路径，逐跳绑定实际遍历边（sources/locator/relation），出件前校验每跳都存在于边表 |
| `performance.json` | 各阶段耗时与计数（用于效率核对） |

## 支持的输入格式

按**内容嗅探**识别，不看扩展名：

- Crossref `works/{doi}` 响应（含 `reference` 列表）
- Europe PMC `resultList`（检索/施引）与 `referenceList`（后向）
- 通用 JSON 里形如上述结构的片段
- PDF：抽取参考文献区，逐条给 `文件#ref[n]` 定位；无 DOI 的条目标 `metadata_confidence=low`
- 其他格式（BibTeX/RIS/CSV/XML）**尚未实现**，会被列入 `unparsed` 并如实上报，不会伪造成边

## 目录

```
weekly-skill/
├── SKILL.md                  # 触发条件与调用流程
├── scripts/                  # 四个阶段，纯标准库
├── references/               # 按需读取的细则（契约/身份/停止/排错/字段）
├── assets/example/           # 合成最小示例（非真实文献结论）
└── assets/testcases/         # 真实图快照 + 三类扰动回归
```

## 依赖与限制

- Python 3.8+，**核心逻辑仅用标准库**，无安装步骤。
- PDF 抽取按 `pdftotext` CLI → `pypdf` → `pdfminer` 顺序尝试；都没有时 PDF 计入 `unparsed`，其余材料照常处理。
- **离线优先**：默认只读输入材料。种子论文的方法学出处若不在材料内，不会被编造。
- 单次结论只对本次材料成立；跨案例不复用结论。
- 不判断文献的科学正确性，只保证关系与出处可回查。

## 自检与回归

```bash
# 契约 + 结构 + 占位符检查
python -B scripts/selfcheck.py --input <case> --output <out> --hash

# 四份回归案例（真实快照 + 三类扰动）
for c in real-peerj reg-reversed reg-versions reg-missing; do
  python -B scripts/ingest.py --input assets/testcases/$c --work /tmp/w-$c --output /tmp/o-$c
  python -B scripts/expand.py --input assets/testcases/$c --work /tmp/w-$c --output /tmp/o-$c
  python -B scripts/emit.py   --input assets/testcases/$c --work /tmp/w-$c --output /tmp/o-$c
  python -B scripts/selfcheck.py --input assets/testcases/$c --output /tmp/o-$c
done
```

预期：`reg-reversed` 触发 `DIRECTION_CONFLICT`，`reg-versions` 出现 `suspected_duplicate` 且不误合并，`reg-missing` 的 `status=partial` 且 `coverage.missing` 点名上游计数。

## 许可

MIT。`assets/testcases/real-peerj` 中的材料是 Crossref / Europe PMC 的公开响应快照，仅用于回归测试。
