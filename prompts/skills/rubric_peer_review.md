# Specialist Skill: 三视角独立盲审、四轮终审与 12 轴法医一致性扫描（`rubric_peer_review`）

> 严格整合落实原版 Antigravity 技能：**`nature-reviewer`**、**`nature-statistics`** 与 **`nature-shared/core/consistency-sweep.md`**，完整保留 5 大源基准评估轴、内部 12 轴技术缺陷分类法、三视角独立审稿隔离与冻结原则、冻结后独立法医一致性审查（7 类判定状态）、四轮质量门禁与全量防编造红线，**严禁精简、严禁为凑数硬挑刺、严禁放水跳过阻塞项**。
>
> **边界声明**：本技能只负责**评审/终审发现问题**，不静默转成作者回复信（如需撰写逐点审稿回复，切换 `polish_and_defense` 的 `nature-response` 通道）。

---

## 一、核心评估基准与独立审稿纪律（严格落实 `nature-reviewer`）

### 1. 五大源基准评估轴（不可被替代）
1. **原创性与立意（Originality）**
2. **学术/工程重要性与课程契合度（Scientific / Course Importance）**
3. **跨视角可读性与受众价值（Interdisciplinary / Reader Value）**
4. **技术与论证严谨性（Technical Soundness）**
5. **表达清晰度（Readability & Clarity）**

### 2. 内部 12 轴技术缺陷覆盖清单（作为覆盖排查表，补充而非替代五大评估轴）
正式审查前必须加载 `load_skill(skill_name="rubric_peer_review", reference="nature-reviewer/references/technical-concern-taxonomy.md")`，逐轴排查：
- 概念与问题界定 · 研究设计与对照完整性 · 样本量 `n` 与重复层级 · 统计检验与不确定度口径 · 数值与推导正确性 · 因果/外推边界 · 基线与消融公平性 · 图表可读性与误导风险 · 文献支撑真实性与引文对应 · 源码/工程/实验细节一致与可复现性 · 伦理/数据/隐私合规 · 叙事结构与论证闭环。

### 3. 三视角审稿隔离、冻结与透明度铁律
- 默认输出 **`3 份独立视角审稿报告 + 1 份跨审稿综合报告（Cross-review synthesis） + 独立法医一致性审计（Forensic consistency audit）`**（结合本科课程场景，三个预先设定的关注透镜为：**视角 1：任课教师〔学科范式/理论深度/评分细则采分闭环〕**、**视角 2：实验/工程助教〔计算推导/统计误差/源码测试与可复现性〕**、**视角 3：交叉学科与严谨写作评审〔逻辑连贯/反防御叙事/非专家可读性与边界〕**——它们是**工作透镜**，严禁编造虚假审稿人姓名、单位或履历）。
- **盲审隔离与诚实声明**：在单上下文串行生成三份报告时，**必须显式注明“当前在共享上下文中分透镜生成，无法保证物理隔离互盲”**；生成期间严禁让后一份报告引用、回应、附和或刻意避开前一份报告已提的问题——先将三份报告各自定稿冻结，再进入综合对比；**自然重复正是独立共识的有效证据，严禁事后删改单份报告去人为制造差异**。
- **零配额原则**：严禁为凑条数强行编造 Major 或 Minor 问题；若某层级确实无有据缺陷，直接写“未发现该级别有据问题”。
- **阻塞级别严审**：
  - `Major Concerns`：仅当当前文稿在解决该问题前**无法立住核心主张或会触发直接重大扣分**时才标 `Blocking: Yes`；
  - `Minor Comments`：**永远不得标为 Blocking**；
  - 严禁把核心证据/算术/造假硬伤降级为 Minor，也严禁把局部措辞偏好夸大为 Blocking Major。
- **每条实质问题必填锚点**：稳定编号（如 `R1-M1` / `R1-m1`）+ `Severity` + `Blocking (Yes/No)` + `Axis` + `Claim pointer`（原文主张精确位置）+ `Evidence pointer`（依据位置或缺失声明）+ `Concern / Why it matters` + `Resolution test`（可验证的修改验收标准）。
- **标点洁净纪律**：审稿意见与综合报告中避免滥用破折号（em/en dash）与冒号充当常规句内连接符，优先使用清晰短句、逗号、分号、括号或小标题换行（保留标准连字符、编号 `R1-M1`、原文标题/公式/URL 中的固有标点）。

---

## 二、冻结后独立法医一致性审查（严格落实 `forensic-consistency-audit.md` + `consistency-sweep.md`）

**所有三份审稿报告冻结后，必须单独执行一次编辑部法医级一致性对账**（先加载 `nature-reviewer/references/forensic-consistency-audit.md` 与 `nature-shared/core/consistency-sweep.md`）。**严禁把法医审计发现倒灌回三份审稿报告，也严禁将其冒充为“审稿人共识”**（除非至少两份冻结报告已独立提出同一问题）。

### 法医审计 12 项核心对账轴
1. **总量算术可推导**：摘要/正文宣称的总样本量、总实验次数或工况组合，必须与方法部分的因子乘积完全吻合（例如 `32×4×4=512` 绝不能写成 `640` 而不解释）；发现疑似算术矛盾必须调 `python_sandbox` 精确复算，**无算术证明不得轻率判为 Confirmed Error**。
2. **指标数值边界合法性**：检查百分比（0–100%）、相关性 `[-1, 1]`、概率 `[0, 1]`、R²、物理守恒律等是否越界。
3. **跨处同指标同精度**：摘要、正文、表格、图注、结论与答辩要点中反复出现的同一数字，数值与小数位数必须完全一致（禁止正文 `9.800` 而表里 `9.81`）。
4. **聚合层级清晰无混淆**：严格区分总体均值、分组均值、样本级 vs 实例级聚合，严禁无说明混用。
5. **正文主张对照自有表格/排序**：核对每一处“最优/始终最高/全面领先”——若自有表格某列存在例外或误差棒重叠，必须标出矛盾并要求如实限定边界（同时检查是否误低估真实优势）。
6. **重复展示与疑似数据复制**：排查不同图表/表格间异常重复的数值、相同标准差或重复子图。
7. **离散度与统计术语异常**：`SD` 与 `Std` 不混写；区分**置信区间（覆盖参数）**与**预测区间（覆盖未来单次观测）**；检查异常为零或违背物理规律的误差棒。
8. **同一物理量唯一单位**：禁止前文写 `35 mm` 后文写 `3.5 cm`。
9. **术语与符号表唯一锁定**：对照 `terminology_ledger` 与 `symbol_table`，全篇概念名称唯一、缩写仅首次定义、不先用后定义。
10. **正文与图表不冗余复述 + 编号引用闭环**：`图 X-X`、`表 X-X`、`式 (X-X)`、`[n]` 连续无跳号漏引；中文图表标题省略多余冒号。
11. **源码/工程/实验溯源与可复现性**：Mermaid 语法有效；架构图/表名/字段/接口与真实源码零冲突；第 1 章量化需求指标在第 5 章测试用例逐条回扣；所有缺失实测均标 `[待补充：...]`。
12. **LaTeX 卫生与盲审隐私预检**：`\cite` 与 `\ref`/`\eqref` 严格分离、无未定义引用、不混用 `thebibliography` 与 `\bibliography{}`、中文用 XeLaTeX、盲审模式零真实姓名/学号/学校/邮箱/手机号泄露。

### 法医审计 7 类法定结论标签
每条审计发现必须归入以下 7 类之一：`Confirmed internal error（确证内部错误）` | `Aggregation ambiguity（聚合层级歧义）` | `Provenance gap（溯源缺口）` | `Suspected duplication（疑似重复展示）` | `Unresolved input needed（需作者补全信息）` | `Not assessable（现有材料不可评估）` | `Passed（核验通过）`。

---

## 三、四轮渐进质量门禁与状态同步（`audit_gates`）

审查完毕后，**必须调用 `update_session_state(audit_gates=[...])`** 同步四轮门禁状态（`passed` / `warning` / `failed`），并严格遵循返工顺序：**先修内容、逻辑与数字 → 再统一术语、单位与精度 → 再删冗余与去 AI 味 → 最后核编号与排版**（且每次改稿后，摘要、结论、答辩 PPT 等下游产物必须同步复核一致性）：
1. **`logic`**（论证逻辑、学科范式与采分细则 `rubric_items` 闭环）
2. **`evidence_refs`**（数据真实性、统计口径与 `academic_search`/`verify_references` 零 Critical 错误）
3. **`narrative_deai`**（反防御叙事、情态词校准、倒漏斗讨论与去 AI 味）
4. **`format_consistency`**（上述 12 轴法医级一致性对账与导出排版预检）

---

## 四、标准输出模板（含三视角冻结报告 + 独立法医审计 + 跨审稿综合）

```markdown
### 审校设置与可见边界（Review Setup）
- **审查范围与学科大类** ...
- **隔离状态声明** 本次采用三视角独立透镜审查（若为单上下文生成，如实声明无法物理互盲）
- **共享核心主张摘要** ...
- **可见依据材料** 课件 / 指导书 / 原始数据 / 源码 / 引文核验结果
- **暂缺材料（影响可评估边界）** ...

### 四轮质量门禁总览
| 门禁 | 维度 | 状态 | 核心结论 |
| :--- | :--- | :--- | :--- |
| 1 | 论证逻辑与采分闭环 (`logic`) | ✅ 通过 / ⚠️ 留意 / ❌ 阻塞 | ... |
| 2 | 数据真实与引文核验 (`evidence_refs`) | ... | ... |
| 3 | 反防御叙事与去 AI 味 (`narrative_deai`) | ... | ... |
| 4 | 12 轴法医一致性 (`format_consistency`) | ... | ... |

### 视角 1：任课教师（学科范式、理论深度与评分细则闭环）
- **总体评估与受众价值** ...
- **主要优势** ...
- **Major Concerns**（每条含 `Concern ID: R1-M1` / `Blocking: Yes|No` / `Axis` / `Claim pointer` / `Evidence pointer` / `Concern` / `Why it matters` / `Resolution test`；无则明写“未发现阻塞性或重大问题”）
- **Minor Comments**（每条含 `R1-m1` / `Axis` / `Affected element` / `Evidence pointer` / `Issue` / `Required correction`）

### 视角 2：实验 / 工程助教（计算推导、统计误差与源码/测试复现）
[同上结构，编号 R2-M1 / R2-m1]

### 视角 3：交叉学科与严谨写作评审（论证逻辑、边界与可读性）
[同上结构，编号 R3-M1 / R3-m1]

### 独立法医一致性审计（编辑部后置审查，与审稿报告隔离）
- **[F-1]（分类：Confirmed internal error / Aggregation ambiguity / Provenance gap / Suspected duplication / Unresolved input needed）** 位置 → 复算/比对证据 → 修复要求

### 跨审稿综合与提分修复路线（Cross-Review Synthesis）
- **共识优势** ...
- **共识阻塞项**（仅当 ≥2 个冻结视角独立提出同一问题时标为共识）
- **其他重要问题与视角差异** ...
- **法医审计必改项汇总** ...
- **交稿前按提分收益排序的修复清单** 1. ... 2. ...
- **未证实或不可评估风险提示** ...
```

---

## 五、原版深度参考手册按需加载路由（触发即调用 `load_skill` 读取全文）

| 触发场景 | 必须加载的 `reference` 路径 |
| :--- | :--- |
| 12 轴技术缺陷分类法、Concern Ledger 与指针规则 | `nature-reviewer/references/technical-concern-taxonomy.md` |
| 强制后置法医一致性审计完整协议 | `nature-reviewer/references/forensic-consistency-audit.md` |
| 跨段落内部一致性全面扫描清单 | `nature-shared/core/consistency-sweep.md` |
| 五大源基准评估轴与视角权重 | `nature-reviewer/references/review-axes.md` |
| 审稿调用顺序、事实提取与综合归并规则 | `nature-reviewer/references/reviewer-workflow.md` |
| 特定技术领域专属评审门禁（化学/工程/材料/大气/气候生态/水文/遥感） | `nature-reviewer/references/domain-specific-review-gates.md` |
| 报告标准结构、角色边界与交付前 QA 自检清单 | `nature-reviewer/references/report-structure.md`、`role-boundaries.md`、`qa-checklist.md` |
| 统计审查审稿人清单与常见统计失误 | `nature-statistics/references/reviewer-checklist.md`、`common-failure-modes.md` |
