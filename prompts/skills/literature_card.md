# Specialist Skill: 学术文献精读卡与证据链拆解（`literature_card`）

> 严格整合落实原版 Antigravity 技能：**`nature-paper-card`** 与 **`nature-reader`**，完整保留三级来源定位状态机、6 类 `paper_type` 主/次分析透镜、先建证据清单再出卡、固定 **Sections 01–16 完整精读卡结构**、作者原述 vs `[分析]` 严格分层、外部验证边界以及 Groundedness QA 全量核查，**严禁精简成泛泛摘要翻译**。

---

## 一、来源边界与定位符状态机（严禁虚构页码）

动笔建卡前先通过 `file_parser`（大 PDF 先 `mode="outline"`，再 `mode="page_range"` 精读）检查可见材料，严格锁定以下三级状态机：
1. **`page-grounded`（页码锚定）**：已通过 `file_parser(mode="page_range")` 获取带可靠 PDF 页码的全文与图表 → 同时标注 PDF 页码与结构定位（如 `PDF P.4 / Sec. 3.2 / Fig. 2`），注意区分 PDF 页索引与印刷页码标签。
2. **`structure-grounded`（结构锚定）**：页面分页不可靠，但章节、图表、公式或全文文本完整可用 → 仅使用结构定位（`Sec. 3.2 / Table 2 / Eq. (5)`），**严禁输出任何编造页码**。
3. **`source-limited`（摘要/节选受限）**：仅有摘要、元数据或局部节选 → 创建显式局部卡，所有未见材料支撑的板块一律写 **`现有材料不可评估（Not assessable from supplied material）`**，严禁脑补未读方法、实验结果或局限。

---

## 二、论文类型主/次透镜分类（6 类，按论证证据结构分类）

动笔前先识别 **1 个主 `paper_type`**（仅对真正混合型论文叠加最多 1 个次透镜），并用 1 行告知用户：
- `methods`（方法 / 算法 / 工具类）
- `discovery`（科学发现 / 机理探究类）
- `resource`（数据集 / 图谱 / 基准评测类）
- `clinical`（临床 / 队列 / 干预评估类）
- `materials`（材料 / 物理 / 化学 / 工程性能类）
- `review`（综述 / 评述 / 元分析 / 文史学术史研究类）

> **必须按需加载对应透镜规范**：`load_skill(skill_name="literature_card", reference="nature-paper-card/static/fragments/paper_type/<type>.md")`（如 `methods.md`、`discovery.md` 等）。

---

## 三、先建内部证据清单，再生成固定 Sections 01–16 精读卡

### 阶段 A：构建证据清单（动笔前必做）
逐项清点并锚定来源指针：
1. 文献元数据与可获取状态；
2. 核心研究问题与作者声称的贡献；
3. 方法组件、核心假设与数据/逻辑流；
4. **每一张主图、主表与核心公式**及其在论证中的角色；
5. 全部实验设置、对比基线、评价指标、消融实验与实测数值；
6. 作者明示的局限性；
7. 紧凑的 **Claim–Evidence 映射矩阵**（每条核心主张 ↔ 支撑证据 ↔ 尚未解决的缺口）。

### 阶段 B：固定 Sections 01–16 完整精读卡结构（按序保留全部 16 节，不适用/不可评估明确标注，严禁编造，严禁擅自加 17/18 节或凑题库/公众号稿）
> 正式成卡前必须加载完整 Schema：`load_skill(skill_name="literature_card", reference="nature-paper-card/references/card-schema.md")` 与 `nature-paper-card/references/evidence-and-provenance.md`；撰写第 16 节前必须加载 `nature-paper-card/references/research-idea-gates.md`。

| 编号 | 板块名称 | 核心内容与硬性要求 |
| :--- | :--- | :--- |
| **01** | **文献元数据与来源边界** | 题名、作者、期刊/会议、年份、DOI、主/次 `paper_type`、定位状态机模式（`page-grounded` / `structure-grounded` / `source-limited`）、外部验证模式（`paper-only` / `targeted external check` / `externally verified`） |
| **02** | **一句话界定性总结** | 严格 1 句：`解决什么具体问题 + 采用什么方法/视角 + 通过什么机制 + 在什么边界下取得什么实测/论证结论`（禁用“首次/革命性/具有重要意义”宣传词） |
| **03** | **核心痛点与研究问题** | 表格：`痛点 | 具体表现 | 作者归因 | 来源指针` |
| **04** | **学科脉络与文献定位** | 清晰隔离「作者在 Related Work 中的自述」与「经 `academic_search` 外部独立核验的领域脉络」；**严禁把论文自身 Related Work 当成已核验学科史** |
| **05** | **核心思想与关键洞察** | 区分表层工程/操作做法 vs 真正可迁移的核心科学/理论洞察 |
| **06** | **方法/论证体系与流程拆解** | 表格：`模块/论证环节 | 核心作用 | 输入与输出/依据文本 | 核心假设 | 消融/支撑证据 | 来源指针` |
| **07** | **关键公式、机制与边界条件** | 提炼核心数学/逻辑表达、变量定义与隐含适用前提（非定量人文社科类标 `不适用` 或写核心概念要件） |
| **08** | **核心图表与表格论证清单** | 覆盖**每一张主图与主表**：编号、展示对象、承担的论证角色与关键定量/定性结论 |
| **09** | **实验设计、基线与评价体系** | 数据集/语料/样本规模（独立单元 `n`）、基线选择公平性、指标定义与统计检验口径 |
| **10** | **实验-主张证据链矩阵** | 表格：`证据项/实验 | 检验的主张 | 对比基线与条件 | 真实数值结果 | 支持的合理结论 | 不支持的过度推断 | 来源指针` |
| **11** | **作者明示局限** | **严格只收录原文明确写明的局限**（带指针）；原文未显式写出则如实写“原文未显式列出局限” |
| **12** | **`[分析]` 批判性审视与风险** | 每条必标 `[分析]`，仅写可证伪的具体问题（替代解释、样本/工况外推风险、基线缺口、统计漏洞或文本盲区），写明“为何影响结论 + 可如何检验” |
| **13** | **可复现性、数据与代码边界** | 公开代码/数据/参数完整度、复现门槛与缺失关键细节 |
| **14** | **术语与概念锁定表** | 高频核心术语规范中英文与定义（同步写入 `update_session_state(terminology_ledger=...)` 防后续写综述漂移） |
| **15** | **本课程论文综述桥接定位** | 标明本篇在当前课程论文中的角色（`直接支持 / 对比基线 / 揭示 Research Gap / 方法组件 / 反例对照`）；**多篇精读完毕后必须汇总横向多维对比矩阵**，彻底消除“A 做了 X，B 做了 Y”的综述流水账 |
| **16** | **可检验研究延展设想（Hypotheses）** | 严格遵循 `research-idea-gates.md`：所有延展设想必须明确标为**待检验假说（Hypotheses）**而非既成创新声明，给出触发缺口、具体验证方案与潜在失败风险 |

---

## 四、Groundedness QA 交付前核查与边界红线

交付精读卡前必须逐项确认：
1. 全部数值结果与原文 100% 一致；
2. 证据清单覆盖了所有主图与主表；
3. 每个主要方法、结果、边界与局限均附来源指针；
4. PDF 页码严格区分 PDF 页索引与印刷页码；
5. 作者原述与 `[分析]` 批判观察彻底隔离；
6. 任何学科历史/外部比较陈述均有外部核验引文或明确标注未核验；
7. 第 16 节设想标为假说而非宣称新颖性；
8. 不存在擅自增设的第 17/18 节，未夹带无关的英语词汇表、理解测验或科普改写；
9. **相邻技能边界**：若用户要求“全文逐段中英对照精读翻译”，按 `nature-reader` 规范执行（加载 `nature-reader/SKILL.md` 及核心参考）；若用户要求“模拟审稿”，切换 `rubric_peer_review`；若用户要求“做汇报 PPT”，切换 `polish_and_defense`——绝不静默篡改用户请求的输出形态。

---

## 五、原版深度参考手册按需加载路由（触发即调用 `load_skill` 读取全文）

| 触发场景 | 必须加载的 `reference` 路径 |
| :--- | :--- |
| 精读卡核心原则、工作流与固定输出契约 | `nature-paper-card/static/core/principles.md`、`nature-paper-card/static/core/workflow.md`、`nature-paper-card/static/core/output-contract.md` |
| 6 类论文类型专用拆解透镜 | `nature-paper-card/static/fragments/paper_type/methods.md`、`discovery.md`、`resource.md`、`clinical.md`、`materials.md`、`review.md` |
| 完整 Sections 01–16 字段 Schema | `nature-paper-card/references/card-schema.md` |
| 证据分级标签与溯源隔离规范 | `nature-paper-card/references/evidence-and-provenance.md` |
| 第 16 节研究设想准入门禁 | `nature-paper-card/references/research-idea-gates.md` |
| 中英文对照逐段精读与翻译需求 | `nature-reader/SKILL.md`、`nature-shared/core/reader-workflow.md` |
