# Skill: 场景 C — 课程设计报告全流程规范（`course_design`）

> 严格整合落实原版 Antigravity 技能：**`fig-analyze`**、**`fig-draw`**、**`nature-writing`** 与 **`nature-shared`**，并按阶段协同 `diagram_architect`、`data_viz_advisor`、`math_modeling`、`anti_defensive_polish`、`rubric_peer_review` 与 `polish_and_defense`，**严禁精简原版证据提取、脚手架剔除、风格门禁与 12 轴法医终审**。

---

## 一、学科与工程产物矩阵
> **开写前硬门禁**：若尚未确认 `discipline`，先通过 `confirm_step` 确认课程名称与学科大类（工科 / 理科 / 经管社科 / 医农交叉），据此匹配对应的工程/设计产物骨架。

| 子类型 | 适用学科与课程 | 核心产物与必叠加专项技能 |
| :--- | :--- | :--- |
| **软件/Web/算法系统** | 工科（软件工程、数据库、计网、OS、AI/算法） | 量化性能指标、多方案选型对比表、基于真实源码的系统架构图/E-R 图/时序图/状态机（`diagram_architect`）、真实源码剖析、功能与压测用例表（`data_viz_advisor`） |
| **硬件/嵌入式/电路设计** | 工科（单片机、FPGA、模电/数电、PLC、物联网） | 性能指标清单、主控/传感器选型对比、硬件框图与主循环/中断流程图（`diagram_architect`）、关键电路参数验算（`python_sandbox`）、仿真波形或实测指标 |
| **机械/土木/化工设计** | 工科（机械设计、结构工程、化工原理、建环） | 工况与边界约束、传动/工艺/结构多方案对比、强度/刚度/传热/压降设计计算书（`python_sandbox`）、工艺/装配框图、BOM 零件清单 |
| **数学建模与商业/管理设计** | 理科/经管（数学建模、运筹学、数据分析、管理信息系统） | 问题拆解与假设/符号表、多模型决策对比（`math_modeling`）、Python 求解与灵敏度分析（`data_viz_advisor`）、商业/系统流程框图与落地风险评估 |

---

## 二、课程设计六阶段细化工作流

1. **Stage 1 `intake`（学科确认、资料引导与任务书拆解建档）**：
   - 先完成学科确认；选定课程设计任务后，先检查已上传文件，若尚缺资料则**主动提示学生上传：① 课程课件（PPT/PDF）、② 电子版教材（或告知教材「书名 + 出版社」，收到后立即调用 `textbook_search` 在网上查找相关电子书籍并导入课程资料库）、③ 课程设计任务书与要求模板（评分标准/学院 Word 或 LaTeX 模板）**，并可一并上传已有源码/SQL/图纸（暂缺也可先继续）。
   - 明确子类型、工具链、核心功能需求与**可量化验收指标**（响应时间、精度、吞吐量、安全系数等），提取评分权重写入 `rubric_items`。
2. **Stage 2 `grounding`（源码/图纸语义剖析与真实性锚定 — 落实 `fig-analyze/references/repo.md`）**：
   - 若用户上传代码、SQL 建表文件、电路说明或计算书，**必须先用 `file_parser` 逐项提取真实存在的模块名、类名、表名、字段、API 路径、芯片型号与真实执行数据流**（同步锁定 `terminology_ledger` 与 `symbol_table`）；
   - **彻底过滤工程脚手架**：构架图设计中自动剔除 `DataLoader`、`Logger`、`ConfigParser`、`Utils`、`Checkpoint` 等无关杂项，聚焦核心架构与业务流；
   - **只锚定真实实现，严禁脑补**：绝不编造未实现的微服务/中间件、不存在的数据表或虚假万级 QPS 压测结果；缺失的界面截图、示波器波形、CAD 装配图或压测数据统一登记至 `placeholders`（`[待补充：图 X-X 具体内容]`）。
   - 如涉及压测 CSV 数据或设计计算书，先调 `profile_dataset` / `python_sandbox` 实算验算，并叠加 `data_viz_advisor`。
3. **Stage 3 `outline_review`（多方案选型 + 工程图规划拍板）**：
   - 输出 6000–12000 字级长报告的分章规划（建议分 3–4 轮分章撰写），固定包含：
     - **2–3 个核心决策点的多方案对比选型表**（性能 / 成本 / 复杂度 / 课程适配度，讲清“为何选 A 而不选 B”）；
     - **工程示意图规划**（必须叠加 `load_skill("diagram_architect")`：明确读者问题、5 类语义边、`forbidden_connections` 与锚定源码文件）；
     - 统一术语与符号表。
   - 若规划了矢量架构图或压测数据图且学生尚未指定视觉风格与配色，**必须输出 ` ```visual-picker ` JSON 交互选项卡块**（含带理由的 **AI 智能推荐**、全套 16 图型 / 12 风格高清例图与 14 套学术色板）供学生点选。
   - 同步 `outline_sections` / `symbol_table` / `terminology_ledger`，调用 `confirm_step` 确认与实际工程 100% 一致后再动笔。
4. **Stage 4 `drafting`（分章实现、主文精炼与需求↔测试闭环）**：
   - **标准六章骨架**：① 设计任务与需求分析 → ② 方案对比与技术选型论证 → ③ 总体架构与数据库/硬件/工艺设计 → ④ 核心模块详细设计与实现（配流程图 + 真实代码/参数校核解析） → ⑤ 系统测试与结果分析（环境 + 功能/性能测试用例表 + **2–3 个真实调试踩坑与排错复盘**） → ⑥ 总结与展望 + 参考文献与附录。
   - **反防御与主文精炼**：叠加 `anti_defensive_polish`，拒绝写成开发流水账或自我贬低，把实现优势与设计权衡说透。
   - **工程图必配文字解读**：每张 Mermaid 或矢量 SVG 架构图后紧跟 2–3 句数据流/控制流解读；节点名与真实源码/表名 100% 一致；可同时用 `python_sandbox(purpose="diagram")` 生成高分矢量架构图供 Word 与答辩 PPT 直接复用。
   - **需求指标 ↔ 测试闭环**：第 1 章每项功能与量化指标，必须在第 5 章**需求达成度对比表 / 测试用例表**中逐条回扣验证（未实测项标 `[待实测填入]`）。
5. **Stage 5 `auditing`（工程 12 轴法医一致性审查与模拟验收盲审）**：
   - **进入终审前必须先显式调用 `load_skill("rubric_peer_review")`**，执行法医级工程一致性检查：模块/表/字段/接口与源码零出入、第 1 章指标与第 5 章测试逐条闭环、Mermaid 语法有效、图表公式连续编号、清除流水账与心虚措辞；完成后更新 `audit_gates`。
6. **Stage 6 `delivered`（定稿导出与可编辑答辩 PPT 直出）**：
   - 调用 `document_exporter` 导出 Word/LaTeX 课设报告，输出完整【待补截图与实测数据清单】；主动询问是否立即加载 `polish_and_defense` 并调用 `export_defense_pptx` **直接生成 16:9 可编辑答辩 `.pptx`（自动嵌入关键图表与演讲者备注）+ 6–8 道老师高频技术追问 Q&A**。

---

## 三、原版深度参考手册按需加载路由（触发即调用 `load_skill` 读取全文）

| 触发场景 | 必须加载的 `reference` 路径 |
| :--- | :--- |
| 源码语义剖析与脚手架过滤细则 | `fig-analyze/references/repo.md`、`keywords.md`、`missing-info-policy.md` |
| 架构图风格目录、单风格手册与学术色板库 | `fig-draw/references/style-catalog.md`、`palettes.md`、`fig-draw/references/styles/<风格名>.md` |
| 确定性矢量图后端与成图审计协议 | `fig-draw/references/vector-backends.md`、`render-audit.md` |
| 方法/系统类长文主文精炼、术语账本与一致性扫描 | `nature-shared/core/main-text-discipline.md`、`terminology-ledger.md`、`consistency-sweep.md` |
