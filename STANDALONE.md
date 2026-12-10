# v0.8.0 作为独立工具

本仓库的 `weekly-skill/` 在 tag `v0.8.0` 上是一个**可直接运行**的命令行工具：
读一个案例目录，产出契约化结果与可复核的证据表。它不依赖本赛事的任何脚手架。

## 用法

```bash
SKILL=/path/to/weekly-skill
python -B $SKILL/scripts/ingest.py    --input /path/to/case --work /tmp/work --output /tmp/out
python -B $SKILL/scripts/expand.py    --input /path/to/case --work /tmp/work --output /tmp/out
python -B $SKILL/scripts/emit.py      --input /path/to/case --work /tmp/work --output /tmp/out
python -B $SKILL/scripts/selfcheck.py --input /path/to/case --output /tmp/out
```

输入目录需要一个 `case.json`（含 `case_id`、`seed`、`materials`、`output_contract`）与材料文件。
`--depth` 控制扩展层数（默认 2），`--max-per-layer` 控制软上限（默认 40）。

## 产出

| 文件 | 内容 |
|-|-|
| `result.json` | 严格按 `output_contract` 出件 |
| `REPORT.md` | 人读报告 |
| `paths.json` | 每一跳到种子的路径，逐跳绑定实际遍历边 |
| `edges.csv` / `nodes.csv` | 完整边表与节点表 |
| `coverage.json` | 覆盖度与缺口分类 |
| `audit.json` | 契约字段映射与缺口 |
| `performance.json` | 各阶段耗时 |

## 已验证的性质

- 每一跳的证据来自真正连接这两个节点的那条记录（`tests/regression_anchor.py` P1）
- `--depth 1` 不产生越界路径、层级计数或二层候选（P2）
- 非种子两端的边只标 `lateral`，真实方向另记为 `citation_direction=from_cites_to`（P3）
- 身份合并保留证据：作者只存姓 / 姓+首字母、题名期刊前缀、重音差异
- 缺记录、方向冲突、疑似重复、未解析材料分别记账，不互相顶替

## 限制

- 不做全文精读、不判科学正确性、不猜摘要里没有的作用。
- 结论只对该案例材料成立；跨案例不复用。

版本固定在 `v0.8.0`（commit 见 `git describe`）。本为本赛事提交并取得 **70.0** 分的版本。
