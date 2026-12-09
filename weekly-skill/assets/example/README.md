# 最小调用示例（示例，非真实案例结果）

本目录全部内容为**合成数据**，只用于演示接口与完整流程，不构成任何真实文献结论。

- `case.json` — 虚构种子 `10.5555/example.seed`，含严格模式 `output_contract`
- `materials/mini.json` — 虚构 Crossref 风格材料（3 条参考，其中 1 条无 DOI）
- `materials/mini_citations.json` — 虚构 Europe PMC 风格施引材料（2 条）
- `expected_output/result.json` — 上述输入跑出的示意结果，**示例**
- `expected_output/REPORT.md`、`edges.csv` — 示意人读报告与边表，**示例**

复现：

```bash
python scripts/ingest.py    --input assets/example --work /tmp/ex-w --output /tmp/ex-o
python scripts/expand.py    --input assets/example --work /tmp/ex-w --output /tmp/ex-o
python scripts/emit.py      --input assets/example --work /tmp/ex-w --output /tmp/ex-o
python scripts/selfcheck.py --input assets/example --output /tmp/ex-o
```

正式案例必须重新读取实际材料，**不得复用本示例的结论**。
