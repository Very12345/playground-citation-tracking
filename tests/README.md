# 回归测试

## `regression_anchor.py` — 路径出处与限深一致性

复现并锁定三类缺陷（合成最小案例，标识符均为假值）：

| 检查 | 旧版表现 | 期望 |
|-|-|-|
| P1 出处绑定 | `seed→A→B` 的这一跳取到无关的 `X→B` 的 locator | 必须取实际遍历的 `A→B` 的 locator |
| P2 限深 | `--depth 1` 仍返回 442 条二跳路径与二层计数 | 不得出现超过 depth 的路径、层级或二层候选 |
| P3 分组 | 不可达的 `X→B` 被标成 `backward` | 非种子两端的边只能是 `lateral` |

```bash
python tests/regression_anchor.py --skill weekly-skill --label current
```

退出码：`0` 全过、`2` 有失败、`1` 运行本身出错。

## 真实案例指标

`../tools/metric_multisource.py`（开发工作区内）在真实 Crossref/Europe PMC 多来源共享目标案例上量化对比：

- 错误出处跳数、悬空跳数、越界路径数、二层泄漏数、不可达边数
- 保留的有效引用数（backward / forward / lateral）
