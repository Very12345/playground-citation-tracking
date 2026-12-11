# 示例二：引用图写在 case.json 里

有些 case 不提供 Crossref/Europe PMC 响应，而是把图直接放在 `case.json`：
一个论文容器（`papers` / `records` / `works` / `nodes` …）加一组边
（`edges` / `links` / `citation_edges` / `reference_graph` …），端点常用内部 id（如 `P1`）。

`scripts/casegraph.py` 负责识别这种形状：把内部 id 解析成 DOI/本地 id 规范形式，
也读论文对象里嵌套的 `references` 与 `cited_by`。

**本目录是示例，不是正式案例结果。** 运行方式：

```bash
python -B /skills/weekly-skill/scripts/run.py \
  --input /skills/weekly-skill/assets/example-case-graph \
  --work /tmp/work --output /tmp/out
```

示意输出（`expected_output/`）：`status=success`，后向 1 条、前向 1 条。
