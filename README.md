# Citation tracking skill — 引文追踪与关联文献发现

北大专场第五期学术效率赛 · 第 04 题参赛作品。

一个可被 Agent 直接加载的 Skill：从一篇种子论文出发，后向沿参考文献找方法与数据出处、前向沿施引文献找后续工作，输出**每条边带方向与出处**、**身份合并带证据**、**缺口如实标注**的文献集。

## 作品位置

提交作品在 [`weekly-skill/`](weekly-skill/) 目录：

- [`weekly-skill/SKILL.md`](weekly-skill/SKILL.md) — 触发条件、调用流程、铁律与异常处置
- [`weekly-skill/scripts/`](weekly-skill/scripts/) — 四个阶段脚本（Python 标准库，无第三方依赖）
- [`weekly-skill/references/`](weekly-skill/references/) — 按需读取的细则
- [`weekly-skill/assets/example/`](weekly-skill/assets/example/) — 合成最小示例（**示例，非真实结论**）
- [`weekly-skill/assets/testcases/`](weekly-skill/assets/testcases/) — 真实引用图快照 + 三类扰动回归
- [`weekly-skill/METHOD.md`](weekly-skill/METHOD.md) — 方法说明与边界

## 设计要点

1. **方向是显式字段**：`cites` + `backward/forward` 分离，两源方向矛盾时保留双方证据，不静默二选一。
2. **关联不是引用**：`method_related` 必须有具体共同证据，禁止画成引用边。
3. **两档身份合并**：DOI 一致才合并；同题不同 DOI 标 `suspected_duplicate`。
4. **缺口是输出的一部分**：三种"缺失"分别记账，不把"没查"说成"没有"。
5. **契约优先**：`result.json` 的字段名/层级/枚举在运行时从 `case.json` 读取。

详见 [`weekly-skill/METHOD.md`](weekly-skill/METHOD.md)。

## 快速验证

```bash
cd weekly-skill
for c in real-peerj reg-reversed reg-versions reg-missing; do
  python scripts/ingest.py --input assets/testcases/$c --work /tmp/w-$c --output /tmp/o-$c
  python scripts/expand.py --input assets/testcases/$c --work /tmp/w-$c --output /tmp/o-$c
  python scripts/emit.py   --input assets/testcases/$c --work /tmp/w-$c --output /tmp/o-$c
  python scripts/selfcheck.py --input assets/testcases/$c --output /tmp/o-$c
done
```

需要 Python 3.8+，无需安装任何包。

## 许可

MIT，见 [LICENSE](LICENSE)。`assets/testcases/real-peerj` 内的材料为 Crossref / Europe PMC 公开响应快照，仅用于回归测试。
