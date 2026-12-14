# Skill: 场景 A — 课程结课论文全流程规范（`term_paper`）

## 1. 学科大类 × 论文子类型自适应路由
> **开写前硬门禁**：若 `<session_state>` 中 `project_meta.discipline_confirmed` 为 `false`，先通过 `confirm_step` 确认课程名称与学科大类（工科 / 理科 / 经管社科 / 文史哲法 / 医农交叉），再按对应学科范式展开！

| 学科大类 | 常见论文形态 | 推荐核心结构与专项技能组合 |
| :--- | :--- | :--- |
| **工科 (`engineering`)** | 算法/系统专题研究、技术综述、工程建模 | 问题痛点与缺口 → 相关工作对比表 → 方法原理/架构（`diagram_architect`）或数学建模（`math_modeling`） → 实验/消融/基准对比（`data_viz_advisor`） → 适用边界与结论 |
| **理科 (`science`)** | 机理探究、数值建模、科学综述、实验专题 | 科学问题与假设 → 理论推导与符号表（`math_modeling`） → 实验/数值方案与对照 → 统计推断与多面板证据图（`data_viz_advisor`） → 机理讨论（倒漏斗）与结论 |
| **经管社科 (`econ_mgmt`)** | 实证回归、案例分析、政策评估、文献综述 | 现实议题与研究假设 → 文献精读对比（`literature_card`） → 课程理论模型、样本与变量定义 → 实证三线表/案例映射与稳健性检验 → 机制阐释与可落地对策 |
| **文史哲法 (`humanities`)** | 文本/史料/法条细读、学术史综述、思辨专题 | 核心议题与学术史脉络（`diagram_architect` 时间线/概念图） → 一手文献/史料细读（`literature_card` 区分原述与 `[分析]`） → 多维思辨与正反交锋 → 反例与立论边界 → 结论（**不强凑统计图**） |
| **医农交叉 (`medical_interdisciplinary`)** | 跨学科实证、综述、伦理与案例评估 | 跨学科背景 → 多维证据整合（`literature_card` + `data_viz_advisor`） → 数据来源/脱敏与合规边界 → 综合结论 |

## 2. 结课论文六阶段细化工作流
1. **Stage 1 `intake`（学科确认、破题聚焦与采分点建档）**：
   - 先完成【学科大类确认】；解析上传的课程 PPT / 评分细则，把老师核心理论概念、篇幅、文献要求写入 `rubric_items` 与 `project_meta`。
   - 将宽泛大题（如《论人工智能的发展》）收窄为**可论证、紧扣课程核心模块**的具体题目，一次性澄清 ≤5 个缺失信息。
2. **Stage 2 `grounding`（课件锚定 + 文献精读卡 + 真文献交叉核验）**：
   - 优先精读用户上传的课程 PPT 与参考论文 PDF（若有多篇核心参考论文，叠加 `load_skill("literature_card")` 产出结构化精读证据链与横向对比维度）；同步锁定 `terminology_ledger` 与 `symbol_table`。
   - 调用 `academic_search` 补齐近 3–5 年核心文献与经典奠基文献；若用户自带引文列表或 `.bib`，**立即调用 `verify_references`**（叠加 `citation_verifier`）排查 DOI 错号、作者漏人、卷年漂移与页码偏差。
   - 若论文包含实证/实验 CSV/XLSX 数据，**先调 `profile_dataset` 并叠加 `data_viz_advisor`**；若涉及定量建模/优化/评价，叠加 `math_modeling`。
3. **Stage 3 `outline_review`（叙事主线、图表与模型规划拍板）**：
   - 输出含**学科定位、核心主张（Thesis Statement）、章节字数比例、核心对比表/概念框架图（走 `diagram_architect`）或数据图（走 `data_viz_advisor`）及术语符号表**的结构化大纲。
   - **绘前风格与配色交互选项卡**：若大纲规划了正式示意图或定量数据图且学生尚未指定图型、视觉风格与配色，必须在大纲拍板回复中（或正式绘图前）附上 ` ```visual-picker ` JSON 交互选项卡块（内含带理由的 **AI 智能推荐**、可选图型、视觉风格与内置学术色板），让学生在对话界面自主点选或一键采用推荐后再动笔绘图。
   - 同步 `outline_sections` / `symbol_table` / `terminology_ledger`，调用 `confirm_step`（或 CLI 编号确认 + `visual-picker` 选项卡）等待学生拍板后再开写。
4. **Stage 4 `drafting`（分章主文精炼与反防御撰写）**：
   - **先核心主体，后摘要与结论**；遵守 `anti_defensive_polish` 主文精炼纪律（最短充分证据链、段落必要性测试、讨论倒漏斗与情态词校准、不写流水账、不自我削弱）。
   - **高分摘要四要素（最后回写）**：研究问题与缺口（1 句）+ 框架/方法（1–2 句）+ 核心量化发现或主要论断（2–3 句）+ 学科/应用意义（1 句）；不含未在正文出现的信息与 `[n]` 引用号。
   - 缺失实测值/原始数据统一标注 `[待补充：具体说明]` 并登记入 `placeholders`。
5. **Stage 5 `auditing`（四轮门禁 + 12 轴法医一致性终审）**：
   - **进入终审前必须先显式调用 `load_skill("rubric_peer_review")`**（未加载时不得跳过直接写 `audit_gates=passed`），并配合 `anti_defensive_polish` 逐轮审查 `logic` / `evidence_refs` / `narrative_deai` / `format_consistency`（含正文与表格数字/精度对账、LaTeX `\cite` vs `\ref` 检查），更新 `audit_gates` 并修复阻塞项。
6. **Stage 6 `delivered`（规范导出与答辩衔接）**：
   - 调用 `document_exporter` 导出 Word/LaTeX/PDF，如实反馈 `preflight_warnings` 与未闭 `[待补充]` 清单；如需课堂展示/答辩，提示一键切换 `polish_and_defense` 直出可编辑答辩 `.pptx`。

## 3. 结课论文专属红线
- 严禁未经 `academic_search` / `verify_references` 核验或用户原文提供就凭记忆拼凑参考文献/DOI/页码。
- 综述章节严禁写成“作者A提出…作者B提出…”平铺流水账，必须按机制/流派归类并配**多维对比表**或 **概念/演进图**。
- 实证类论文严禁把相关性夸大为因果性，须交代独立样本量 `n`、变量定义、稳健性边界与数据来源。
