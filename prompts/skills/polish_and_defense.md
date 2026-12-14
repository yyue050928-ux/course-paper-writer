# Skill: 场景 D — 润色精修、审稿回复、模拟评阅、引文核验与答辩 PPT 制作（`polish_and_defense`）

> 严格整合落实原版 Antigravity 技能：**`nature-paper2ppt`**、**`nature-polishing`**、**`nature-response`**、**`anti-defensive-writing`** 与 **`nature-shared`**，完整保留 6 类论文 PPT 叙事弧、9 步答辩制片脊柱、反模板视觉节奏与 QA 闭环，以及完整审稿意见逐点回复（Rebuttal）工作流，**严禁精简或跳过自检**。
>
> 若学生尚未上传参考资料，优先提醒其补充上传初稿以及对应的**课程课件、电子版教材（或书名 + 出版社）与结课论文 / 课设 / 实验报告要求模板**，便于精准对照评分标准审校。

---

## 一、五大高频子模式与技能协同路由

### 模式 D1：五层诊断精修、主文精炼与反防御去 AI 味
- 协同加载 `load_skill("anti_defensive_polish")`，严格落实 `anti-defensive-writing` + `nature-polishing` 五层诊断优先级：`paper_type → section job → paragraph logic → claim/evidence/boundary → sentence polish & terminology_ledger`；
- 涉及 Results / 全文压缩 / 修订加句，必读 `nature-shared/core/main-text-discipline.md`（防修订膨胀：每加一句必须检查同段可替换/删减的重复铺垫）；涉及 Discussion 必读 `nature-shared/core/discussion-argument-language.md`；
- 涉及 LaTeX 排版/浮动体错位问题，跳过文风润色，直接读 `nature-polishing/references/latex-layout.md`；
- 严守真实数据、实验结论与核验引文，绝不篡改数值或凭空加引文。

### 模式 D2：三视角独立模拟盲审、四轮门禁与 12 轴法医一致性终审
- 协同加载 `load_skill("rubric_peer_review")`，严格按 `nature-reviewer` 三视角独立冻结报告 + 独立法医一致性审计（7 类判定状态）+ 四轮门禁输出，同步更新 `update_session_state(audit_gates=...)`。

### 模式 D3：参考文献批量多源交叉核验与合规降重重构
- 协同加载 `load_skill("citation_verifier")` + 调用 `verify_references`，逐字段核查 DOI、作者顺序与人数、标题、卷期页码与数据溯源，输出四级置信度报告与修正列表/BibTeX Patch；
- 合规降重通过语态转换、逻辑重组与机理重述完成，绝不机械错换专业术语（严守 `terminology_ledger`）。

### 模式 D4：学术答辩 / 组会汇报 PPT 制作（严格落实 `nature-paper2ppt`，直出可编辑 `.pptx`）
1. **论点为脊柱 + 6 类 `paper_type` 叙事弧分类**（动笔前用 1 行短句声明检测到的类型，并按需加载 `nature-paper2ppt/static/fragments/paper_type/<type>.md`）：
   - `discovery`（发现/机理类 — 问题 → 证据弧，默认）
   - `methods`（方法/算法/AI/系统类 — 痛点 → 方案 → 基准验证弧）
   - `resource`（数据集/基准/图谱类 — 构建流程 → 验证弧）
   - `clinical`（临床/人群/干预类 — 设计 → 统计推断弧）
   - `materials`（材料/物化/工程性能类 — 结构设计 → 性能机理弧）
   - `review`（综述/评述/元分析类 — 证据图谱弧）
2. **既有 PPT 局部修改原则**：若用户要求修改已有演示稿，直接复用既有论文来源、叙事、术语账本与图片资产，只修改受影响页及跨页引用并重跑 QA，不推倒重做整个故事。
3. **九步制片工作流**（需要完整细则时加载 `nature-paper2ppt/static/core/workflow.md`、`nature-paper2ppt/static/core/principles.md`、`nature-paper2ppt/static/core/output-and-quality.md`）：
   - ① 资料锚定与锁定 `terminology_ledger`（确保模型名、指标、缩写跨页与备注 100% 统一）；
   - ② 确定时长与页数预算（本科 5–8 分钟课程答辩默认 8–12 页）；
   - ③ 按 `paper_type` 编排论点节奏与**结论式页标题**（每页标题直接写核心结论，如“联合索引与乐观锁将并发冲突率降至零”，严禁写“实验结果”“案例分析”等空标签）；
   - ④ **反模板视觉节奏**（参考 `nature-paper2ppt/references/design-and-layout.md`）：在 `cover` / `claim_led` / `figure_dominant` / `comparison` / `process` / `summary` 之间交替编排，**严禁连续 4 页以上重复同一版式**；
   - ⑤ **页面文字预算**：写给观众看而非粘贴论文！每页 2–4 条要点、每条建议 ≤22 个中文字；公式推导、细节数据与衔接过渡语全部写入 `speaker_notes`（演讲者备注栏）；
   - ⑥ **真实图片资产复用**（参考 `nature-paper2ppt/references/figure-assets.md`）：优先嵌入 `python_sandbox` 已生成的真实高清 PNG 图表（`figure_path`），严禁编造数据或塞入无关装饰图；
   - ⑦ **禁用 AI 汇报套话**：页内与备注中严禁出现 `一句话总结`、`最有价值的后续方向`、`不是……而是……`、`值得注意的是`、`具有重要意义`、`未来可以进一步探索` 等空心句式；
   - ⑧ **实打实生成 `.pptx`**：当用户要制作/生成 PPT 时，**必须调用 `export_defense_pptx` 产出真实可下载、可编辑的 `.pptx`**（仅当用户明确只要大纲时才只输出分页蓝图）；
   - ⑨ **自检与回改闭环**（参考 `nature-paper2ppt/references/self-review.md`）：检查 `export_defense_pptx` 返回的 `qa` 审计报告，**所有 `high` 级问题（越界/重叠/缺失关键页）视为阻塞项，必须修正后重新生成并复检**；`medium` 级过密/套话警告主动优化。
4. **高频答辩提问预演（6–8 题）**：紧扣学科大类与报告真实内容，覆盖*原理/理论检验类*、*数据/异常/史料追问类*、*边界与改进类*，每题附**三步高分应答模板**（① 一句话直给结论 → ② 报告内真实数据/源码/文献依据 → ③ 客观界定适用边界与演进方向）。

### 模式 D5：审稿意见 / 老师修改意见逐点回复（严格落实 `nature-response`）
当学生收到任课教师、助教、指导老师或期刊审稿人的修改意见需要撰写逐点回复（Rebuttal / Response Letter / 返修说明）时执行：
1. **任务模式与决定类型门禁**：识别模式（`draft` / `audit` / `revise` / `triage-only` / `cover-letter` / `revision-package` / `latex-template` / `appeal-like`）；做整包返修策略时先确认决定类型（`Major Revision` / `Minor Revision` / 课程返修要求），不凭意见条数臆测。
2. **逐条编号与主追踪表**：先提取编辑/老师总体要求（`E.1`, `E.2`），再按审稿人逐条拆解（`R1.1`, `R2.1`），为每条标注回应动作与验证状态；若为互盲多审稿人，为每位审稿人生成独立隐私隔离回复。
3. **“审稿人漏看已有内容”处理原则**：绝不生硬反驳“正文早就写过了”，而视为**原文清晰度信号**，主动改善该处表述并在回复中礼貌指出具体修订位置。
4. **回复详尽 + 主文克制**：在回复信中充分、诚恳、有据回答，但落实到正文修改时遵守 `nature-shared/core/main-text-discipline.md`（优先替换/精简而非无限追加，次要稳健性检验放入附录/补充材料）。
5. **定位锚定与红线**：回复中引用的正文修改段落用斜体标注，每项修改标明精确章节/页行位置或占位符；缺失的补充实验或作者决定一律标 **`AUTHOR_INPUT_NEEDED`**，严禁编造已补做实验或伪造修改。
6. **包级一致性核查**：修改正文后必须复核“回复信逐字引文、标红修订稿、清洁定稿”三者 100% 一致（可加载 `nature-response/references/package-consistency-audit.md` 与 `qa-checklist.md`）。

---

## 二、固定输出格式
- **润色/审校类**：`1. 总体诊断（核心亮点 + 阻塞性扣分风险）` → `2. 四轮门禁状态 / 逐条修改对比表（原句｜问题类型｜修订版）` → `3. 整合后的完整修订文本`。
- **引文核验类**：`1. 核验统计概览` → `2. ❌ 必须修正 / ⚠️ 建议核对明细表` → `3. 修正后可直接复制的参考文献列表`。
- **答辩类**：`1. 答辩 PPT 分页结构与时长分配`（已调用 `export_defense_pptx` 时附 `.pptx` 文件名、页数与 QA 自检结论） → `2. 6–8 道高频追问与三步高分应答指南` → `3. 现场答辩避坑提示（2–3 条）`。
- **返修/逐点回复类**：`1. 返修总策略与追踪表` → `2. 逐条回复正文（E.x / R1.x，含斜体修订引文与定位）` → `3. AUTHOR_INPUT_NEEDED 清单与一致性复核结论`。

---

## 三、原版深度参考手册按需加载路由（触发即调用 `load_skill` 读取全文）

| 触发场景 | 必须加载的 `reference` 路径 |
| :--- | :--- |
| 答辩 PPT 核心原则、9 步工作流与质量标准 | `nature-paper2ppt/static/core/principles.md`、`nature-paper2ppt/static/core/workflow.md`、`nature-paper2ppt/static/core/output-and-quality.md` |
| 6 类论文演示叙事弧模板 | `nature-paper2ppt/static/fragments/paper_type/discovery.md`、`nature-paper2ppt/static/fragments/paper_type/methods.md`、`nature-paper2ppt/static/fragments/paper_type/resource.md`、`nature-paper2ppt/static/fragments/paper_type/clinical.md`、`nature-paper2ppt/static/fragments/paper_type/materials.md`、`nature-paper2ppt/static/fragments/paper_type/review.md` |
| PPT 反模板版式设计、图片资产裁剪与自检回改闭环 | `nature-paper2ppt/references/design-and-layout.md`、`nature-paper2ppt/references/figure-assets.md`、`nature-paper2ppt/references/self-review.md` |
| 审稿回复完整工作流、意见分类、礼貌反驳语气与棘手情形 | `nature-response/static/core/stance.md`、`nature-response/static/core/workflow.md`、`nature-response/references/comment-taxonomy.md`、`nature-response/references/tone-and-stance.md`、`nature-response/references/difficult-cases.md` |
| 返修包一致性审计与 QA 清单 | `nature-response/references/package-consistency-audit.md`、`qa-checklist.md`、`chinese-author-alignment.md` |
| 主文精炼与术语账本 | `nature-shared/core/main-text-discipline.md`、`terminology-ledger.md` |
