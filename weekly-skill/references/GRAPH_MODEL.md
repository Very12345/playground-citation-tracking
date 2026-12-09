# 边表与节点字段字典

## 节点（`/app/output/nodes.csv`，`graph.json.nodes`）

| 字段 | 含义 | 例 |
|-|-|-|
| `work_id` | 本文流程内的稳定标识：`doi:<小写DOI>` 或 `epmc:<SOURCE>:<ID>` 或 `title:<题名前8词>` | `doi:10.1371/journal.pcbi.1005510` |
| `title` | 材料中的原始题名（截断 300 字符） | `Software carpentry: ...` |
| `year` | 整数年份，未知为 `null` | `2016` |
| `doi` | 规范化 DOI，未知为 `null` | `10.1371/journal.pcbi.1005510` |
| `sources` | 该节点出现在哪些材料类型 | `["crossref_work","europepmc_references"]` |
| `locators` | 逐条来源定位 | `materials/seed_crossref.json#/work/reference/12` |

## 边（`/app/output/edges.csv`，`result.json.edges`）

| 字段 | 含义 | 取值 |
|-|-|-|
| `from` | 引用方 | work_id |
| `to` | 被引用方 | work_id |
| `relation` | 关系类型 | `cites`（引用）或 `method_related`（仅关联，**不得出现在引用边里**） |
| `direction` | 相对种子的方向 | `backward`（种子→被引）/ `forward`（施引→种子）/ `lateral`（关联） |
| `direction_verified` | 方向是否被来源明确支持 | `true`/`false`；`false` 时必须在 `uncertainty` 说明 |
| `sources` | 支持该边的材料类型 | 数组 |
| `locators` | 支持该边的具体定位，逐条可回指 | 数组，`文件#JSON指针` |
| `evidence` | `result.json` 中给单一定位（首条 locator） | 同上 |

## 方向速记

种子 = S，某文献 = X：

- `S → X`，`direction=backward`：X 是 S 的**参考文献**（方法/数据出处）
- `X → S`，`direction=forward`：X **引用** S（后续工作）
- `X ↔ S` 无引用但有共同证据：`relation=method_related`，`direction=lateral`

写反了就是最严重的正确性错误：读者会以为种子引用了还不存在的未来工作。

## 定位语法

`材料文件相对路径#JSON 指针`，例如：

```
materials/europepmc_references.json#/response/referenceList/reference/3
materials/seed_crossref.json#/work/reference/66
```

审阅方式：在该 JSON 里按指针路径取到对象，即为断言该边的**原始记录**。PDF 材料用 `文件#page=12`。

## 覆盖度（`coverage`）

| 字段 | 含义 |
|-|-|
| `backward_total` / `forward_total` | 本次实际产出的条数 |
| `sources` | 参与的材料类型 |
| `missing` | 缺口说明列表：上游计数 vs 可获取条数、某方向无记录等 |

`missing` 为空不代表完美覆盖，只代表没有**可检测到的**差异。
