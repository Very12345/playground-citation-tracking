# 输出契约处理

## 契约在哪

`/input/case.json` 的以下键任一即可（按此顺序探测）：`output_contract`、`outputContract`、`expected_output`、`output`。值是对象，通常含 `type/properties/required/additionalProperties`，也可能只给字段清单。`emit.py` 已实现该探测。

## 三种形态

| 形态 | 特征 | 出件策略 |
|-|-|-|
| 严格 schema | `additionalProperties: false` | 只写 `properties` 里的键；多余信息进契约允许的槽位（`uncertainty`/`errors`/`notes`） |
| 宽松 schema | 无 `additionalProperties` 或为 true | 契约字段 + `_meta`（边表指针、审计摘要） |
| 仅字段清单 | 数组或纯字符串列表 | 按名字映射，缺失的填类型正确的空值 |

## 映射与空值

字段名不可猜。按"精确名 → 别名表 → 类型正确空值"三级处理，别名表在 `scripts/emit.py` 的 `ALIASES`，常见对应：

| 契约常见写法 | 本文流程产出 |
|-|-|
| `citations` / `citing` / `cited_by` / `forward` | `forward`（谁引用种子） |
| `references` / `referenced_works` / `backward` | `backward`（种子引用谁） |
| `related` / `related_works` | `related`（仅方法关联） |
| `edges` / `citation_edges` / `graph` | `edges` |

没有产出的必填字段，按 schema 类型填空串/空数组/空对象/0，并在 `audit.json.gaps` 记录**字段名与原因**。宁可有据的空，不可省略或改型。

## 读不到契约时

`STATUS=error CODE=CONTRACT_MISSING`。此时按保底结构交付，并在 `uncertainty` 写明"契约缺失，以下结构为本流程默认"：

```json
{"case_id":"...","status":"partial","seed":{},"backward":[],"forward":[],"related":[],
 "edges":[],"coverage":{"backward_total":0,"forward_total":0,"sources":[],"missing":[]},
 "uncertainty":"output_contract missing from case.json"}
```

## 出件后必查

1. `python -m json.tool result.json` 能解析（严格 UTF-8，无尾逗号）。
2. `case_id` 与 `case.json` **全等**（含大小写与前后缀）。
3. 契约必填项齐全，枚举值在允许集合内。
4. 无占位符残留（`selfcheck.py` 会扫 `TODO`/`actual-case-id`/`示例`）。
5. `additionalProperties: false` 时，顶层键集合 == 契约 properties 键集合。
