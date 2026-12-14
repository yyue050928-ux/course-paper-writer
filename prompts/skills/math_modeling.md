# Specialist Skill: 数学建模拆题、多模型决策、论文写作与 LaTeX 规范（`math_modeling`）

> 严格整合落实原版 Antigravity 技能：**`math-modeling-solver`**、**`math-modeling-paper`** 与 **`mathmodel-latex-skill`**，完整保留 5 阶段互动解题工作流、12 类数学本质拆解、95+ 场景决策矩阵与冲突裁决、文献检索硬上限、算法与代码全量定制、国赛/美赛 13 节写作红线、四轮自审 + 去 AI 味指南以及 CUMCM/MCM LaTeX 严格排版与隐私预检规则，**严禁精简或跳过任何环节**。
>
> **核心理念**：决策矩阵、Cookbook、Playbook、代码模板全部是**知识参考**而非**唯一决策指令**。必须结合题目具体约束、数据特征、文献证据与团队判断做出**有理由的选择**，绝不机械照搬。

---

## 一、解题五阶段互动工作流（严格落实 `math-modeling-solver`）

### Step 0：入口识别与阶段间纪律
先判断用户切入阶段（有新题目→阶段 1；已有分析求推荐→阶段 2；需先查文献→阶段 1.5；已定模型求推导/代码→阶段 3；已完成建模衔接论文→阶段 4；匹配已知国赛 A/B/C 或美赛 D/E/F 题型→加载对应 Playbook 作思路参考）。
- **每阶段必须停留**（调用 `confirm_step` 或明确请用户确认），等待用户拍板后再推进；允许用户显式跳过或回退阶段；
- **首次交互确认代码语言偏好**：物理/工程类（A 题）默认 MATLAB（或在沙箱用 Python 验证），数据/ML 类（C 题）默认 Python，优化类（B 题）两者均可。

### 阶段 1：拆题分析（12 种数学本质判定）
**强制按需加载**：`load_skill(skill_name="math_modeling", reference="math-modeling-solver/references/problem-decomposition.md")`
1. 提取题目核心信息，对每个子问题判定数学本质（共 12 类）：
   - 预测/回归 · 分类/判别 · 评价/排序 · 优化/决策 · 机理/物理 · 聚类/分组 · 关联/因果 · 博弈/策略 · 几何/运动学 · 统计推断/实验设计 · 网络科学/图论 · 生态系统/环境
2. 明确每个子问题的：`输入变量`、`输出目标`、`硬/软约束条件`、`关键难点`、`子问题间数据流串联关系`与`整体建模流程图`。
3. 末尾检查是否匹配已知题型（`math-modeling-solver/references/playbooks/` 12 本 Playbook），仅作思路参考而非照搬；生成供阶段 1.5 使用的 2–3 组中英文核心检索关键词。
4. 停留等待用户确认拆题结果。

### 阶段 1.5：文献检索（用文献支撑模型选择，严守硬上限）
**按需加载**：`math-modeling-paper/references/literature-review.md`（第一部分「文献检索」）
- **🚨 硬性上限（防止无限搜索）**：
  - 最多执行 **5 次检索调用**（`academic_search` / `web_search` 合计 ≤5 次，英文 2–3 次 + 中文 2–3 次）；
  - 找到 **5–8 篇高度相关论文**（或前 3 次已满意）立即停止；不自动级联 T2/T3 回退；
  - 若用户表示不需要检索/已有文献/时间紧迫，直接跳过进入阶段 2。
- **期刊含金量分级**：英文优先 SCI Q1/Q2，中文优先一级学报/核心期刊（EI/SCI/CSSCI/CSCD），普刊/会议短文尽量不引用。
- **输出文献检索摘要**：按子问题汇总检索式、关键发现、方法分布（按期刊级别排序，含 Author/Year/期刊/级别/性能）与对本题启示；停留确认。

### 阶段 2：多模型匹配与冲突裁决（每子问题 ≥2 候选）
**强制按需加载**：`load_skill(skill_name="math_modeling", reference="math-modeling-solver/references/model-selection-matrix.md")`（完整 95+ 场景决策矩阵与冲突裁决规则）
- **冲突裁决优先级**：① 题目明确强调的核心特征 > ② 问题变量规模（小规模 <100 变量优先精确算法 LP/IP，大规模切启发式） > ③ 团队熟悉度与可解释性需求。
- **矩阵使用原则**：每行理解为「候选模型 A vs 候选模型 B 的场景权衡」，不视为唯一标准答案；多条目同时匹配时列出各条目指向并给出对比权衡；结合阶段 1.5 文献证据标注「文献支撑」或解释偏离理由。
- **固定输出表格字段**：`数学本质` | `场景特征` | `匹配的矩阵条目` | `候选模型 A（适用条件）` | `候选模型 B（适用条件）` | `文献证据` | `选择建议` | **`不选 A 的具体边界条件`**。
- 停留等待用户拍板模型选择。

### 阶段 3：算法展开、公式推导与定制代码求解
**强制按需加载对应领域 Cookbook + `code-templates/`**：
- 优化类 → `cookbook-optimization.md` | ML/数据类 → `cookbook-ml.md` | 评价类 → `cookbook-evaluation.md` | 机理类 → `cookbook-mechanistic.md` | 统计类 → `cookbook-statistical.md` | 图论/网络类 → `cookbook-network.md` | 聚类类 → `cookbook-clustering.md` | 博弈类 → `cookbook-game-theory.md` | 美赛 D/E/F 专项 → `mcm-specific-guide.md`。
1. 从 Cookbook 提取“问题适配框架”，将本题具体变量、约束、边界条件映射进去，同步写入 `symbol_table`（符号 + 含义 + 单位）；
2. **从具体问题出发推导公式**（严禁抄教科书通用公式）；
3. 输出标准 `Algorithm / Input / Output / Steps` 伪代码；
4. **代码模板全量问题定制**：加载对应代码模板后，**将全部变量名、函数名、注释改写为本题具体物理/业务符号与推理理由**（严禁原样粘贴模板名）；
5. 通过 `python_sandbox` 真实运行求解与**至少一项模型检验**（灵敏度分析 ±10%/±20%、残差/误差诊断 MSE/MAE/R²、Monte Carlo 鲁棒性扰动、交叉验证或对比实验），联动 `data_viz_advisor` 绘出高质量收敛曲线/龙卷风灵敏度图/Pareto 前沿；
6. 输出「关键参数说明表」（参数 | 含义 | 取值依据 | 建议范围）。

### 阶段 4：论文衔接（`[PAPER_READY]`）
**强制按需加载**：`math-modeling-solver/references/paper-bridge.md`
- 将前序输出重组为可直接嵌入正文的论文草稿片段：`问题重述草稿`、`问题分析草稿（含文献依据与流程图）`、`文献综述草稿`、`模型建立与求解草稿（公式 + algorithmic 伪代码）`、`附录完整代码`，并输出 `[PAPER_READY]` 信号无缝衔接论文写作。

---

## 二、数模论文写作全流程与 13 节红线（严格落实 `math-modeling-paper`）

### 1. 两赛标准结构与核心差异
| 维度 | 国赛 CUMCM（正文 20–28 页） | 美赛 MCM/ICM（正文 25–26 页） |
| :--- | :--- | :--- |
| **标准章节顺序** | 摘要（1 页，500–800 字）→ 问题重述 → 问题分析（含流程图）→ 模型假设与符号说明 → 数据预处理 → 问题 1–3 建模与求解（末尾嵌灵敏度/误差分析）→ 模型评价与改进 → 参考文献（≥6 条）→ 附录（完整代码+支撑材料） | Summary Sheet（独立 1 页，400–550 词）→ Table of Contents → Introduction（含 Literature Review + Our Work 图）→ Assumptions & Notations（每条带 Justification）→ Data Processing（独立章）→ Model 1–3（每模型起创意名+缩写 + 伪代码）→ Sensitivity Analysis → Strengths & Weaknesses → References（≥5 条，推荐 ≥8 条）→ AI Usage Report（独立 1 页）→ Appendix |
| **评审侧重** | 摘要量化结果、方法正确性、模型检验 | 模型创新性、多模型融合、写作与 Our Work 视觉表达 |
| **特殊项** | 2024 起建议含 AI 使用说明；无目录 | B/D/E/F 题常需 **Memo / Letter**（加载 `memo-writing.md`） |

### 2. 分节不可妥协红线
1. **标题**：国赛点明「研究对象 + 核心方法」；美赛创造有记忆点的标题 + 模型名；严禁直抄赛题或空泛。
2. **摘要（最关键的 1 页）**：
   - **红线 1（每问必有一数）**：每个子问题必须包含至少一个精确量化结果（如 `总利润 4024.48 万元，较基准提升 23.7%`、`R²=0.873, p<0.01`），严禁只写方法不写结果；
   - **红线 2（结果精确）**：美赛需附置信区间、NRMSE、覆盖率等误差指标；严禁编造未运行的求解器结果。
3. **问题重述**：用自己的语言拆题，严禁复制赛题原文。
4. **问题分析（1–2 页）**：**严禁写成“我们将用 A 方法做 X”的方法罗列**；必须按「数学本质 → 输入输出 → 为什么选 A 而不选 B（至少对比 1 个替代方案 + 文献支撑） → 子问题递进数据流 → 难点对策」展开，末尾附**整体建模流程图**。
5. **模型假设**：**严禁废话假设**（删除“假设数据真实可靠 / 忽略偶然因素 / 不考虑突发情况”）；每条假设必须在后文被实质用到；固定格式 `假设 n：……。解释：……`（美赛带 Justification）。
6. **符号说明**：只放核心变量，必含「符号 + 含义 + 单位」。
7. **数据预处理**：不仅写怎么处理，必须写**为什么**（如为何用 Z-score 而非 Min-Max）。
8. **模型建立与求解（七要素）**：`问题目标 → 选择理由 → 问题适配推导公式 → 参数解释 → 求解步骤与伪代码 → 表/图结果展示 → 三段式结果分析（是什么 + 为什么 + 对题目实际意义）`；**红线：论文声称的方法必须与代码 100% 一致**。
9. **模型检验（冲高奖核心）**：必做**灵敏度分析**（±10%/±20% + 龙卷风图/灵敏度曲线）与**误差分析**（MSE/MAE/R²）；加分做 Monte Carlo 扰动、假设验证、替代方法对比、K-fold 交叉验证。
10. **优缺点与改进**：**评价的是「本模型」而非「通用算法」**，缺点写 3–5 条具体建模选择带来的局限，绝不写“数据依赖性强”等万金油空话。
11. **参考文献**：**严禁引用 CSDN、知乎、百度百科、AI 工具**；正文引用与文末列表 100% 双向对应。
12. **附录**：必须包含**完整可运行源代码**（按子问题清晰注释，变量名与论文一致）+ 支撑材料文件列表。
13. **交付前必做四轮自审**：全文完成后**必须加载** `math-modeling-paper/references/self-review-framework.md` 与 `math-modeling-paper/references/de-ai-writing.md`，按 `第1轮论证逻辑 → 第2轮章节结构 → 第3轮表述质量与八类AI痕迹清理 → 第4轮格式规范` 逐轮审查，给出 `✅ 通过 / ⚠️ 有条件通过 / ❌ 不通过` 结论。

---

## 三、数模 LaTeX 项目与 CUMCM 优秀论文硬规范（严格落实 `mathmodel-latex-skill`）

1. **竞赛识别与模板选型**：
   - **MCM/ICM**：`\documentclass{mcmthesis}`，默认含 `\tableofcontents`、`ref.bib`、`Report on Use of AI`，用 `latexmk -pdf main.tex` 编译；
   - **CUMCM**：优先 `\documentclass[withoutpreface,bwprint]{cumcmthesis}`（或 `ctexart` 回退），**强制 XeLaTeX（`latexmk -xelatex main.tex`）**，**严禁用 pdfLaTeX 编译中文模板**；电子版默认**不生成目录**。
2. **参考文献与交叉引用隔离（`use_ref_bib = true` 默认）**：
   - 使用 `ref.bib`（CUMCM 用 `gbt7714` + `gbt7714-numerical` + `\citestyle{numbers}`），**严禁同时混用 `thebibliography` 与 `\bibliography{ref}`**；
   - `\cite{bib-key}` 仅用于文献/软件/数据源；`\label{...}` + `\ref{...}` / `\eqref{...}` 仅用于图/表/公式/算法/附录/章节；严禁拿 `\cite` 引表或 `\ref` 引论文；严禁遗留 `\nocite{placeholder-ref}`；保留 `hypertexnames=false` 防附录锚点冲突。
3. **CUMCM 优秀论文风格铁律**：
   - 一级标题中文顿号（`一、问题重述`），二级标题 `1.1 问题背景`；
   - **严禁独立设置 `总体思路` / `总体模型思路` / `整体思路` 小节**，`问题分析` 按子问题组织（`2.1 问题一的分析`…），路线用模型流程图或短段呈现；
   - **关键词必须为规范建模方法/算法/评价术语**（如 `混合整数规划`、`熵权 TOPSIS`、`敏感性分析`、`蒙特卡洛模拟`），避免纯题目背景词（如 `农作物种植策略`、`蔬菜销售`）；
   - 数据节统一命名为 **`数据预处理`**（禁用 `数据读取与预处理` 等随意标题）；
   - **中文图表标题省略冒号**：`表 1 主要符号说明`、`图 1 模型流程图`（禁用 `图 1:`）；
   - **附录标题格式**：`\thesection` 设为 `附录\mbox{\Alph{section}}`，渲染为 `附录A ...`、`附录B ...`（无视觉空格）；
   - 严禁加入“编译测试结果”“LaTeX 测试说明”等非论文章节。
4. **盲审与隐私铁律**：严禁嵌入真实学校、姓名、学号、指导教师、赛区、邮箱、手机号或致谢；所有标识位仅保留通用占位符（如 `0000000`）。

---

## 四、原版深度参考手册、Cookbook、Playbook 与代码模板按需加载路由

执行到对应环节时，**必须调用 `load_skill(skill_name="math_modeling", reference="<路径>")` 读取完整原文**（传 `reference="list"` 可查看全部 75 份文件）：

| 触发场景 | 必须加载的 `reference` 路径 |
| :--- | :--- |
| 阶段 1 拆题方法论（12 类本质） | `math-modeling-solver/references/problem-decomposition.md` |
| 阶段 2 完整 95+ 场景模型决策矩阵与冲突裁决 | `math-modeling-solver/references/model-selection-matrix.md` |
| 阶段 3 领域算法 Cookbook（按需选 1–2 本） | `math-modeling-solver/references/cookbook-optimization.md`、`cookbook-ml.md`、`cookbook-evaluation.md`、`cookbook-mechanistic.md`、`cookbook-statistical.md`、`cookbook-network.md`、`cookbook-clustering.md`、`cookbook-game-theory.md`、`mcm-specific-guide.md` |
| 阶段 3 完整可运行 Python / MATLAB 代码模板 | `math-modeling-solver/references/code-templates/python/...`、`.../matlab/...`（用 `reference="list"` 查精确文件名） |
| 12 本国赛/美赛端到端例题 Playbook | `math-modeling-solver/references/playbooks/...`（用 `reference="list"` 查对应题型） |
| 阶段 4 建模结果→论文草稿桥接 | `math-modeling-solver/references/paper-bridge.md` |
| 国赛 / 美赛逐章写作详解 | `math-modeling-paper/references/cumcm-guide.md`、`mcm-icm-guide.md`、`problem-type-strategies.md` |
| 摘要写作、模型检验、文献综述、图表代码、美赛 Memo、中英句式 | `math-modeling-paper/references/abstract-writing.md`、`model-validation.md`、`literature-review.md`、`figure-and-code-guide.md`、`memo-writing.md`、`common-phrases.md` |
| 交付前强制四轮自审 & 八类 AI 痕迹清除 | `math-modeling-paper/references/self-review-framework.md`、`de-ai-writing.md` |
| CUMCM 优秀论文排版规范与 LaTeX 模板 | `mathmodel-latex-skill/templates/cumcm/STYLE_GUIDE.md`、`mathmodel-latex-skill/templates/cumcm/main.tex`、`mathmodel-latex-skill/templates/mcm-icm/main.tex` |
