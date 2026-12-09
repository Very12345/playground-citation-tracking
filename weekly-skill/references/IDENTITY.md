# 身份合并：键、阈值与反例

## 合并键（按强度）

1. **规范化 DOI**（最强）：小写、去 `https://doi.org/` 前缀、去尾部标点。同名 DOI 必合。
2. **题名 + 第一作者姓 + 年±1**：题名规范化 = NFKC → casefold → 去标点 → 压空白；只用前 8 个内容词做阻断键，使副标题差异仍能碰撞。
3. **PMID/PMCID/arXiv ID**：跨库同文的主要桥梁，稳定但覆盖不全。

## 判定表

| 情形 | 判定 | 处理 |
|-|-|-|
| DOI 相同 | `merged` | 合并，保留各记录的来源定位 |
| 无 DOI，题名+作者+年一致 | `merged` | 合并；若一方有 DOI 一方没有，DOI 作为主标识 |
| 题名一致，**DOI 不同**且年份差 ≤1 | `suspected_duplicate` | **不合并**，列冲突字段，交人判断（预印本/会议版/期刊版/增补版典型形态） |
| 题名一致，作者或年份不一致 | 不合并 | 视为同名不同文，各自保留 |
| 题名不同，DOI 相同 | `merged` | 以 DOI 为准（题名可能是副标题/翻译差异） |

`expand.py` 的聚类实现即上述规则；`merge_confidence` 字段区分 `merged` 与 `suspected_duplicate`。

## 必须保留的证据

每个合并簇记录：

- `members`：被合并的原始 work_id 列表
- `merge_evidence`：逐条的 `work_id doi=... year=...`
- `merge_confidence`：`merged` / `suspected_duplicate`

结果里出现任何 `suspected_duplicate` 时，`status` 应为 `partial`，并写进 `uncertainty`。

## 反例（不要这样做）

- 只因题名高度相似就合并（同一题名的综述与原始论文、勘误与正文、不同语种版本都会被误合）。
- 把 `suspected_duplicate` 直接写成一个实体而不留原记录——合并错了就再也分不开。
- 用作者顺序差异当作"不同文"的证据：作者顺序在不同库中经常不同。

## 版本关系

能判定时标注 `version_relation`：`preprint` / `conference` / `journal` / `supplement` / `unknown`。判据：DOI 前缀（`10.1101`、`10.21203` 为预印本）、venue 字段、`citationType`、年份先后。**判不出就写 `unknown`**，不要猜。
