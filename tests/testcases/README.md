# 回归测试案例

四个案例共用**同一张真实引用图**，用于把某一类失败单独暴露出来。

| 目录 | 性质 | 检验什么 | 预期信号 |
|-|-|-|-|
| `real-peerj` | **真实**：Crossref + Europe PMC 响应快照，种子 DOI `10.7717/peerj-cs.163` | 正常路径：后向 71 / 前向 13、自环丢弃、跨库身份合并 21 组、上游计数差异 3 条 | `STATUS=ok`，`status=success` |
| `reg-reversed` | 合成扰动 | 3 条参考文献被伪造成"引用种子"，同一对被两方向主张 | `DIRECTION_CONFLICT`，冲突数 3，双方证据保留（后向 71 / 前向 13 不变） |
| `reg-versions` | 合成扰动 | 同题不同 DOI 的预印本孪生 + 同名不同作者/年份的诱饵 | 孪生 `suspected_duplicate` 不合并（后向 72）；诱饵独立 |
| `reg-missing` | 合成扰动 | 前向记录被清空，但上游计数仍为 31/15 | `status=partial`，`coverage.missing` 点名差异 |

`reg-*` 由 `real-peerj` 派生，改动的只有 `materials/` 与 `case_id`；标记为"合成扰动，非真实案例结论"。

材料为公开 API 响应快照（含 `retrieved_at` 与请求 URL），可离线复跑：

```bash
for c in real-peerj reg-reversed reg-versions reg-missing; do
  python scripts/ingest.py --input assets/testcases/$c --work /tmp/w-$c --output /tmp/o-$c
  python scripts/expand.py --input assets/testcases/$c --work /tmp/w-$c --output /tmp/o-$c
  python scripts/emit.py   --input assets/testcases/$c --work /tmp/w-$c --output /tmp/o-$c
  python scripts/selfcheck.py --input assets/testcases/$c --output /tmp/o-$c
done
```
