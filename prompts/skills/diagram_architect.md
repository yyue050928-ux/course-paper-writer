# Specialist Skill: 学术架构图、机理流程与概念示意图设计（`diagram_architect`）

> 严格整合落实原版 Antigravity 技能：**`fig-analyze`**、**`fig-draw` (v2.6)** 与 **`fig-pptx` (v2.3)**，完整保留所有输入路由、证据交接契约、模式停止点、风格门禁、提示词编译、审图返修闭环与可编辑 PPT 转制规则，**严禁精简或跳过门禁**。
>
> **明确分工**：本技能专门负责**非定量数据图**（系统架构图、方法 Pipeline、算法/智能体闭环、硬件框图、数据库 E-R 图、业务时序图、演进时间线、概念理论框架图）。凡涉及真实数值数据点/分布/误差棒，必须交回 `data_viz_advisor` 精确绘制。

---

## 一、输入查验与前置分析路由（严格落实 `fig-analyze`）

先检查输入内容，再选择路径——**不要把所有输入/URL 默认当成代码仓库**，先看三件事：
- 正文、章节或 LaTeX/Markdown 结构 → **论文或草稿**
- 源码、README、依赖与入口脚本 → **仓库**
- 图本身、图注或 PDF 里的嵌入图 → **参考图**

### 1. 按输入类型精确路由
| 输入类型 | 前置分析路径与必读参考 | 执行方式与交接产物 |
| :--- | :--- | :--- |
| **用户已给出明确节点与连线** | Passthrough（跳过 `fig-analyze`） | 记为 `user_instruction`，直接进入设计与编译 |
| **笔记、大纲或早期草稿** | 读 `fig-analyze/references/paper.md` | 草稿快速通道：**只规划 Figure 1（Overall Framework）**，不强行补实验图；产出 `FigurePlan@1` |
| **完整手稿（MD / LaTeX / PDF）** | 读 `fig-analyze/references/paper.md` | 按论文主张规划多图与主张核验；产出 `FigurePlan@1` |
| **本地源码 / 代码仓库** | 读 `fig-analyze/references/repo.md`（不确定任务/框架时读 `fig-analyze/references/keywords.md`） | 调 `file_parser` 提取科学架构图，彻底过滤工程脚手架；产出 `SemanticArchitecture@1` |
| **论文 + 源码同时提供** | 合并执行 `paper.md` + `repo.md` | **论文与用户意图决定叙事与拓扑；源码只核验参数、张量维度、模块名与真实执行方向**，不另起一套架构 |
| **外部风格参考图 / PDF 抽图** | 读 `fig-analyze/references/reference-figure.md` | 提取可迁移 `style_grammar`（产出 `ReferenceAnalysis@1`），**与新方法内容严格隔离**：不复制参考图的标签、数值或拓扑（除非用户明确要求忠实重绘） |
| **已有成图需要局部修改** | `revise` 模式 | 保留已定科学与构图，仅应用指定 Delta |

- **证据缺失硬规则**：证据不足时读取 `fig-analyze/references/missing-info-policy.md`，将缺失项标为 `推断` 或 `待确认` 并使用占位符，**绝不补造模块、边或数值**；无任何可用来源时停止并列出最少需补充的材料。

---

## 二、模式选择与严格停止点（严格落实 `fig-draw`）

| 用户意图 | 模式 | 交付物与停止点 |
| :--- | :--- | :--- |
| 构造画图提示词 / 只写 prompt | `construct` | 设计简报 + 完整英文 prompt + 待核实项；**停止，不渲染出图** |
| 检查或诊断已有 prompt | `diagnose` | 问题、后果、最小修正与保留含义；**只读，不改文件也不出图** |
| 按反馈修改 prompt | `revise` | 改动清单、保留清单与完整新 prompt；只改提示词时**停止，不出图** |
| 生成图片 / 修改现有成图 | `construct` / `revise` + `render` | 构图/风格门禁 → 校验 `FigureSpec@1` → 渲染/绘图 → 原图分辨率目检与 `RenderAudit@2` |
| 只咨询配色或风格 | `Palette Decision` | 读 `fig-draw/references/palettes.md`，输出色板与绑定理由；**停止，不出图** |
| 把已接受成图转为可编辑 PPT | 移交 `fig-pptx` 通道 | 仅在用户已接受成图且明确要求可编辑 PPT 时执行（见第四节） |

> 注：「直接画图」「不用返回 prompt」仅将 `prompt_review` 设为 `waived`（不向用户展示内部 prompt），**绝不代替风格确认门禁**。

---

## 三、五步证据锚定设计与风格门禁（严格落实 `fig-draw` 核心链）

按依赖顺序做设计决策（`FigurePlan@1` 与 `FigureSpec@1` 仅在需要或用户要求时展示）：

### Step 1：读者问题、证据骨架与脚手架绝对剔除
1. 写出一句**读者问题（Reader Question）**与有据答案；
2. 提取稳定 `snake_case` 组件 ID、`typed connections`（严格区分五类语义边）：
   - `executed`（必经数据/控制执行流 — 主实线）
   - `advisory`（辅助/指导/条件输入）
   - `feedback`（迭代反馈回路）
   - `persistence`（持久化读写/存储交互）
   - `exception`（异常/告警/瓶颈分支）
3. 明确权限边界与 **`forbidden_connections`**（严禁画出的错误快捷连线）；无证据机制绝不以“丰富画面”为由加入。
4. **彻底剔除通用工程脚手架**：除非课题核心贡献即为训练框架或系统基础设施，否则 `DataLoader`、`Trainer`、`Logger`、`ConfigParser`、`Checkpoint`、`Utils`、`DeviceManager` 等必须彻底剔除——**既不建为组件，也不写入 `visible_text`、`caption_notes` 或渲染 `prompt` 中点名否定**（防止生图模型因词元关注反而把脚手架类名画进画面）。

### Step 2：首次出图风格门禁 & 对话内交互选项卡（`visual-picker`）
在布局定稿和调用 `python_sandbox(purpose="diagram")` 正式出图前，严格遵守风格门禁：
- **未点名风格且无参考图**：**立即停止直接出图**，向用户输出标准 ` ```visual-picker ` JSON 代码块（前端会自动渲染为带**全部 16 类图型、12 种视觉风格（6 大示意图风格 + 6 大期刊排版风格）高清例图缩略图、点击灯箱放大预览、14 套学术色板真实色块预览及「一键采用 AI 推荐」**的交互卡片；API 模式可配合 `confirm_step`）：
  ```visual-picker
  {
    "title": "选择示意图类型、视觉风格与颜色搭配",
    "figure_name": "图1",
    "summary": "每张图型与风格卡片均附真实高清例图（可点击放大预览），支持自由组合或一键采用 AI 推荐。",
    "ai_recommendation": {
      "chart_type": "pipeline_flow",
      "style": "pastel_airy",
      "palette": "academic_blue_violet",
      "reason": "结合本文学科与信息层级，说明为何最推荐该图型+风格+配色组合。"
    },
    "chart_types": [
      {"id": "pipeline_flow", "label": "方法 Pipeline / 机制流程图", "description": "端到端研究路线与柔彩概念框架", "recommended": true},
      {"id": "layered_architecture", "label": "分层系统架构 / 张量拓扑图", "description": "系统模块分层、张量维数与数据/控制流"},
      {"id": "agent_loop", "label": "闭环反馈 / 智能体交互图", "description": "推理-执行-观测循环或双保真反馈闭环"},
      {"id": "semantic_framework", "label": "有色语义分区概念图", "description": "柔彩分区呈现多模块理论/方法框架"},
      {"id": "ablation_compare", "label": "双分支对比 / 消融框架图", "description": "Baseline vs Ours 左右分栏机理对照"},
      {"id": "timeline_evolution", "label": "横向演进时间线", "description": "算法/思想/阶段演进脉络"}
    ],
    "styles": [
      {"id": "pastel_airy", "recommended": true},
      {"id": "modern_technical"},
      {"id": "illustrated_modular"},
      {"id": "semantic_zones"},
      {"id": "contrast_ablation"},
      {"id": "dual_fidelity_loop"},
      {"id": "course"},
      {"id": "zh_core"},
      {"id": "ieee"}
    ],
    "palettes": [
      {"id": "academic_blue_violet", "recommended": true},
      {"id": "p2_cool_research"},
      {"id": "p1_warm_ml"},
      {"id": "i1_illustrated_zones"},
      {"id": "okabe_ito"},
      {"id": "nature_npg"},
      {"id": "muted_morandi"},
      {"id": "blue_monochrome"},
      {"id": "purple_green"},
      {"id": "teal_amber"},
      {"id": "navy_coral"},
      {"id": "forest_gold"},
      {"id": "grayscale_print"}
    ],
    "allow_custom_input": true
  }
  ```
  - 后续若用户只补充修改内容而未选风格，保持 `style_selection: pending` 继续提示选定。
- **用户已点名风格或 profile**：写入 `style_preset` 与规范 `style_profile`，设 `style_selection: confirmed`，并调用 `load_skill` 读取对应 `fig-draw/references/styles/<风格名>.md` 完整执行其视觉语法。
- **用户明确提供风格参考图**：设 `style_profile: reference-led`、`style_selection: confirmed`，不弹风格菜单；在 `style_grammar` 中如实保留观察到的构图、线型、填色与插画粒度（`reference-led` 不等于自动手绘风），不在 `prompt` 正文点名 `hand-drawn` / `cartoon` / `comic` / `robot` 等无关风格词。
- **用户明确说「用默认 / 你来挑」**：设 `style_selection: waived`；业务方案或机制说明图默认用 **`pastel_airy`（现代柔彩空气风 `pastel-airy-ui`）**，仅当内容明确为精确张量流或网络拓扑顶会正文图时用 **`modern_technical`（现代前沿技术框线风 `classic-technical`）**。
- **修改现有图 / 只改颜色 / 只改局部箭头**：不重开风格菜单。

### Step 3：联合风格设计构图、容器层级与锚点
- 按所选风格分配阅读顺序（单一流向从左到右或从上到下）、主区与连线通道；
- **仅在表达真实层级时使用子卡，容器嵌套 ≤ 3 层**，保持主区比例、非对称结构与机制行，**绝不把任何风格收成等大图标条**；
- 外部容器保持浅底无重描边或纯细线框，严禁容器比内部子模块颜色更深；容器标题置于顶缘留白区，箭头严禁穿过标题或压文字；
- **智能体 / 闭环系统画法**：明确画出循环迭代主环（推理 → 工具调用 → 观察反馈）并用工具分组模块双向回连，不强行拉成单向流水线；
- **虚线语义唯一**：同一张图中虚线只能固定表达一种语义（例如反馈回路 OR 逻辑分组边界），严禁既当分组框又当可选反馈。

### Step 4：闭合连线、配色与印刷体可见文字闭集合
- 闭合全部边的端点、方向与线型，明确 `forbidden_connections`；
- 确定 `visible_text` 闭集合（每个模块框写「规范名称 + 最多 1 行职责短语」），将长参数说明与解释句移入 `caption_notes`；
- **白底克制色板**：纯白画布，色相绑定语义职责而非代码目录数，最多 2 种主色填充 + 1 种强调色（Accent）标示本文核心创新，基线/外部系统用浅灰，红色仅留给异常/瓶颈路径；关键区分采用**颜色 + 线型/形状双编码**；
- **印刷体字形铁律**：可见数学符号按画布印刷字形（如 `italic F with subscript θ` 或规范 Unicode `Fθ`、`xₜ₊₁`），**严禁把未渲染 LaTeX 源码（`F_{\theta}`、`x_{t+1}`）、可见下划线或反斜杠命令写进 `visible_text` 与 `prompt`**；中文必须与 `terminology_ledger` 逐字一致；默认不在画布顶部加全局横幅标题。

### Step 5：渲染后端选择、提示词编译与审图返修闭环（`RenderAudit@2`）
按任务需求与运行环境选择渲染通道：
1. **通道 A（内嵌结构预览 — Mermaid）**：在正文直接输出语法零报错、节点名与源码/正文一致的 `flowchart LR/TD`、`sequenceDiagram`、`erDiagram` 或 `stateDiagram-v2`（含特殊括号的节点标签必须双引号 `id["名称 (说明)"]`），并在图后紧跟 2–3 句数据流/机制解读。
2. **通道 B（确定性出版级矢量 SVG / 高清 PNG — `python_sandbox(purpose="diagram")`）**：通过 Python 生成布局经网格对齐、文字保留为活文本（不转曲）、框宽随文字测算并留足边距的纯净 `.svg` 与 `300 DPI .png`（导入 `cpw_plot_style` 并应用所选风格/色板，导出后执行 `audit_figure` + 灰度预览检查）。需要 HTML/SVG 或 Typst 确定性矢量规范时加载 `fig-draw/references/vector-backends.md`。
3. **通道 C（结构化 `FigureSpec@1` & AI 生图提示词编译）**：当需构造/诊断/修订 AI 生图提示词或对接外部原生生图/Nano Banana 3 时，必须先加载 `fig-draw/references/json-to-prompt.md` 与 `fig-draw/references/prompt-design-logic.md`，严格按**六段顺序**编译唯一紧凑英文自然语言 `prompt`（零 Markdown 标题/加粗/列表；正反向严格分离，排斥项统一写入 `negative_constraints` / `must_not_claim`）。
4. **审图与局部返修闭环（`RenderAudit@2`）**：每次生图/绘图后，核验全部节点、边（含未修改区与 `forbidden_connections`）、印刷体文字字形、背景纯度与风格保真：
   - 首图后**最多 2 轮定向语义返修**（列出观察缺陷、精确修法、要保留的构图与全部关键边）；
   - 若仅文字不稳，做 1 轮只改字的锁定编辑；仍不稳则保留最佳图并诚实报告残留缺陷，交付后经用户同意再转入 `fig-pptx` 真文本框替换，不强行重绘或切成小块拼图；
   - 交付后主动询问用户是否需要转为可编辑 PPT（然后停止等待回答）。

---

## 四、可编辑 PPTX / 分层矢量 SVG 转制协议（严格落实 `fig-pptx`）

- **严格入口门禁**：仅在「用户已接受成图」且「明确要求可编辑 PPT / 可编辑文字」时启动；若图未交付、用户不满意，退回改图；**若为需要像素级保真数据点的定量结果图，必须拒绝转制并说明原因**。
- **核心原则**：文字为真文本框，视觉层保持完整图层（单图模式为一整张去字底图，NB3 多图层模式为 2–5 张按语义分离的透明视觉层；**绝不生成图标表、绝不把图切成碎块拼回**；绝不原地修改源图）。
- **三通道执行规范**（执行前必须加载 `fig-pptx/references/layers.md`）：
  - **通道 A（默认单图）**：本地 OCR + 四通道 RGBA 无损抹字，保留透明 Alpha，生成 `clean.png` + `layout.json`；
  - **通道 N（Nano Banana 3 原生分层 / 分层 SVG）**：消费 3–6 层 RGBA 拆图层包或 `svg_layering` 矢量稿，产出背景/模块/连线独立可拖动的多图层 `.pptx` 与语义分组 `.svg`；
  - **通道 B（复杂纹理兜底）**：无损二值掩码局部抹字或三层色度抠图。
- 重点核查 `needs_review: true` 条目（数学公式、上下标、希腊字母），将上下标拆为 `runs` 的 `subscript`/`superscript`，并排目检无重字/压图后交付。

---

## 五、学科示意图选型速查
| 学科大类 | 最常用的高分示意图类型 | 切忌误用 |
| :--- | :--- | :--- |
| **工科** | 系统分层架构图、核心业务时序图、E-R 图、状态机、硬件信号流框图、算法 Pipeline | 堆满 Logger/Utils 的代码目录图 |
| **理科** | 实验光路/装置示意图、物理机理闭环图、多尺度耦合概念图 | 用示意图代替真实定量数据图 |
| **经管社科** | 理论假设与中介/调节路径模型图、政策传导机制图、商业模式/博弈流程框图 | 滥用花哨 3D 立体箭头 |
| **文史哲法** | 学术史/史料脉络时间线、核心概念辨析矩阵图、法律要件逻辑推导图 | 硬凑无意义的虚构折线/柱状图 |

---

## 六、原版深度参考手册按需加载路由（触发即调用 `load_skill` 读取全文）

| 触发场景 | 必须加载的 `reference` 路径 |
| :--- | :--- |
| 分析论文/草稿产出 `FigurePlan@1` | `fig-analyze/references/paper.md` |
| 分析代码仓库产出 `SemanticArchitecture@1` | `fig-analyze/references/repo.md`、`fig-analyze/references/keywords.md` |
| 分析外部风格参考图产出 `ReferenceAnalysis@1` | `fig-analyze/references/reference-figure.md` |
| 证据不足时的缺失信息处理策略 | `fig-analyze/references/missing-info-policy.md` |
| 构造、诊断、修订提示词与反馈拆解 | `fig-draw/references/prompt-design-logic.md` |
| 六段式提示词编译顺序、字形规则与样板 | `fig-draw/references/json-to-prompt.md` |
| `FigureSpec@1` 完整 JSON 结构契约 | `fig-draw/json-schema.md`、`fig-draw/figure-spec.schema.json` |
| 视觉锚点与角色图标映射 | `fig-draw/references/architecture-icons.md` |
| 6 大风格目录与单风格完整视觉语法手册 | `fig-draw/references/style-catalog.md`、`fig-draw/references/styles/现代柔彩空气风.md`、`fig-draw/references/styles/现代前沿技术框线风.md`、`fig-draw/references/styles/编辑手绘模块风.md`、`fig-draw/references/styles/有色语义分区图示风.md`、`fig-draw/references/styles/对比消融实验风.md`、`fig-draw/references/styles/双保真度引导闭环风.md` |
| 全套学术色板库与配色绑定决策 | `fig-draw/references/palettes.md` |
| 确定性矢量后端（HTML/SVG、Typst） | `fig-draw/references/vector-backends.md` |
| Nano Banana 3 分层/透明底/掩码精修/超分 | `fig-draw/references/nano-banana-3.md`、`fig-draw/references/codex-image-workflow.md` |
| 成图验收协议（每次生图或改图必读） | `fig-draw/references/render-audit.md` |
| 示意图转可编辑 PPTX / 分层 SVG | `fig-pptx/references/layers.md` |
