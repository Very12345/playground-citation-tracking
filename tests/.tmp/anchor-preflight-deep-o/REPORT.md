# 引文追踪报告 anchor-case

- 状态：success
- 种子：Anchor case seed: a paper that builds on F  DOI=10.5555/anchor.seed  resolved=True


| 类别 | 条数 |
|-|-|
| 后向（种子引用，一跳） | 1 |
| 前向（引用种子） | 2 |
| 仅方法关联（共享参考文献） | 0 |
| 二跳文献（被引论文引用） | 2 |
| 边总数 | 5 |

## 后向文献（方法/数据出处）

- [None] The frontier method — `doi:10.5555/anchor.frontier` (crossref_work)

## 前向文献（后续工作）

- [2024] Another later work citing the seed — `doi:10.5555/anchor.citing.two` (europepmc_results)
- [2023] A later work citing the seed — `doi:10.5555/anchor.citing.one` (europepmc_results)

## 仅方法关联（共享参考文献，不画成引用边）

- 本次材料中没有可核验的共同参考文献证据，故未声明方法关联。

## 二跳文献（被引论文引用的文献，不是种子的直接引用）

- [2016] Frontier's own follow-up — 二跳：被 doi:10.5555/anchor.frontier 引用（不是种子的直接引用）
- [2012] A shared evaluation benchmark — 二跳：被 doi:10.5555/anchor.frontier 引用（不是种子的直接引用）

## 二跳（被引论文的参考文献，不是种子的直接后向）

- 二跳节点 2 个；这些边由被引论文指向其参考文献，`from` 不是种子。
- 需要核对二跳链路时，按 `edges.csv` 的 `from` 字段回溯到上一层论文。

## 不确定性

reached depth 2 using the second-layer records present in the materials lateral links are derived only from shared reference lists (bibliographic coupling, >=2 shared works); they are reported in 'related' and never as citation edges
