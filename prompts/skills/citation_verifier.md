# Specialist Skill: 多源引文字段交叉核验、学术检索与数据/代码溯源协议（`citation_verifier`）

> 严格整合落实原版 Antigravity 技能：**`nature-ref-verifier`**、**`nature-academic-search`**、**`nature-citation`** 与 **`nature-data`**，完整保留 DOI 优先校验、三级字段差异对比矩阵、四级置信度、已知局限降级表、6 类学术检索工作流、保守支撑评估以及 8 步数据/代码可用性声明与 FAIR 审计规范，**严禁精简或跳过核验**。

---

## 一、参考文献多源字段级交叉核验（严格落实 `nature-ref-verifier`）

### Step 1：解析三类输入
- **A. 整篇论文/报告**：提取所有 `[N]` 编号条目及文内引用位置，识别每条的 DOI；
- **B. 单条参考文献**：拆解为 `ref_index`、`authors`、`title`、`year`、`journal`、`volume`、`issue`、`pages`、`doi`、`raw_citation`；
- **C. BibTeX 文件（`.bib`）**：逐条解析字段准备校验与 Patch 输出。

### Step 2：多源并行查询策略（Step 2.0 DOI 优先铁律）
1. **Step 2.0（最便宜、最先做 — 覆盖实战 ~75%+ 错误）**：调用 `verify_references` 优先用 **DOI 查 CrossRef**（404 → DOI 本身错号；200 → 比对返回标题/作者/卷期页，不一致即为 **DOI 张冠李戴**）。
2. **多源交叉与降级回退链**：
   - 有 DOI 外文文献 → CrossRef + OpenAlex（通过 `verify_references` 自动交叉）；
   - IEEE 老文献 DOI 404 → 切 `academic_search`（Semantic Scholar / OpenAlex）或 `web_search` 查 IEEE Xplore；
   - 无 DOI 或中文期刊/学位论文 → `academic_search` + `web_search` 核查 CNKI / 万方 / 维普公开页；
   - 实在查不到的古籍/课程讲义/内部报告/老旧学位论文 → 如实标为 `❓ Unverifiable`，绝不谎称已通过。

### Step 3：三级字段差异对比矩阵（逐字段核查，含高频真实陷阱）
#### 🔴 Critical（`needs_fix`，必须修正）
| 检查项 | 判定说明 | 典型陷阱案例 |
| :--- | :--- | :--- |
| **作者姓名/顺序不一致** | 第一作者不同、作者顺序颠倒、完全编造或姓氏残缺（缺名/缩写） | `Smogavec → Leckebusch`、`Vainikainen → Mikhnev` |
| **作者漏人** | 条目作者数少于出版方记录（常见于 5+ 作者论文只录前 3–4 人） | 5 人论文漏录第 5 作者 |
| **页码差异 ≥ 5** | 页码完全不匹配 | `1309-1319 → 1444-1449` |
| **文章号字母误判** | 电子文章号字母被 OCR/模型写成形近数字（`T/7`、`l/1`、`O/0`） | `SPIE 101880T` 误作 `1018807` |
| **标题核心词不一致** | 非大小写/标点差异的实质内容不符 | 指向不同主题或拼凑标题 |
| **DOI 404 或格式错** | DOI 不可解析或末位抄错 | `10.1109/4.482157 → .482187` |
| **DOI 张冠李戴** | DOI 可解析但指向**另一篇完全不同的论文** | 同卷相邻论文 DOI 错挂 |

#### 🟡 Warning（`check_suggested`，建议人工核对）
| 检查项 | 判定说明 | 处理建议 |
| :--- | :--- | :--- |
| **卷年 ≠ DOI 年** | 卷归属年份与在线发表/DOI 年不一致 | 核对正式卷期年份 |
| **Early Access 元数据漂移** | IEEE 等期刊 Early Access 转正刊后卷/期/页/年变化 | **以 CrossRef 正式出版卷期现值为准** |
| **期号缺失** | 有卷无期（如 `17` 缺 `(10)`） | 补齐期号 |
| **作者中间名差异** | `"Rabiner L"` vs `"Rabiner L R"` | 统一遵循目标引文格式 |
| **页码偏差 ≤ 4 / 出版社更名** | 细微页码差或 `IET` vs `IEE` 历史名称变化 | 对照出版方 PDF 确认 |

#### 🟢 Info（仅供参考，无须强改）
- 标题大小写风格（Title Case vs Sentence case）、期刊缩写 vs 全称、连接词 `and` vs `&`。

### Step 4：四级置信度评估
- `✅ Verified`：多源一致，无需修改；
- `⚠️ Check suggested`：存在 🟡 级差异，建议人工复核；
- `❌ Needs fix`：存在 🔴 级差异，必须更正；
- `❓ Unverifiable`：所有可用来源均查不到（中文内部报告/老学位论文/一手古籍等），明确标注请人工核对原文。

### Step 5：已知局限与应对策略
| 局限场景 | 标准应对 |
| :--- | :--- |
| 中文 DOI 不在 CrossRef 中 | 降级至 `web_search` 核查 CNKI / 万方 / 维普公开元数据 |
| IEEE 老文献 DOI 返回 404 | 用标题+作者检索 Semantic Scholar / IEEE Xplore |
| 学位论文无 DOI | 核验标题 + 作者 + 授予单位 + 年份 |
| 产品手册 / 标准 / 专利 | 不做期刊元数据验证，只确认标准号/专利号/官网来源可访问 |
| 单库搜不到 | 切换多源（OpenAlex / CrossRef / Semantic Scholar / arXiv / `web_search`） |

### Step 6：结构化核验报告 + BibTeX Patch 输出
```markdown
## 参考文献交叉核验报告（共 N 条）
- ✅ 已核验一致 (Verified): X
- ⚠️ 建议核对 (Check suggested): Y
- ❌ 必须修正 (Needs fix): Z
- ❓ 暂无法在线查证 (Unverifiable): W

### ❌ 必须修正明细
| 编号 | 问题类型 | 原稿记录 | 权威库核验值 | 来源 |
| :--- | :--- | :--- | :--- | :--- |

### ⚠️ 建议核对明细
| 编号 | 差异项 | 说明与建议 |
| :--- | :--- | :--- |

### 修正后可直接复制的参考文献列表（GB/T 7714-2015 / APA / IEEE / BibTeX Patch）
```

---

## 二、多源学术检索与保守支撑评估（严格落实 `nature-academic-search` & `nature-citation`）

1. **六类检索工作流按需路由**：`multi-source-search`（多源主题检索）、`citation-verification`（文档引文核查）、`mesh-strategy`（医学 MeSH/PubMed 检索式）、`citation-file-mgmt`（`.nbib`/`.ris`/`.bib` 离线转换，无需联网预检）、`reference-mgmt`（BibTeX / 相关论文 / ID 转换）、`strict-other-citation-impact-audit`（严格独立他引与高影响力引用者画像）。
2. **T1 → T2 → T3 来源可靠性分级**：优先权威学术数据库与出版商 API（CrossRef / OpenAlex / Semantic Scholar / PubMed / arXiv），工具失败时如实报告并继续其余来源，绝不静默跳过。
3. **保守支撑评估铁律（落实 `nature-citation`）**：
   - **绝不因标题相关就当作支撑文献**，绝不在未核对摘要或原文的情况下仅凭元数据将其标为支撑证据；
   - 明确区分「直接支持」「部分支持」「背景参考」与「反例/对照」；
   - **结构化作者完整性检查**：若 DOI 返回元数据仅含姓氏而缺名/缩写，必须交叉核验补全，绝不导出残缺 `AU` 字段；
   - **正文与文末 100% 双向对账**：排查所有孤立未引条目、漏列条目、以及 LaTeX 中误用 `\cite` 引图表或 `\ref` 引文献的错误。

---

## 三、数据与代码可用性声明及 FAIR 审计（严格落实 `nature-data`）

凡涉及公开数据集（Kaggle、UCI、国家统计局、CSMAR、GEO 等）、实测数据归档或开源代码仓库时，按八步法规范书写与核查：
1. 明确目标课程/期刊要求（若指定 Nature / NMI，区分独立的 `Data availability` 与 `Code availability` 节）；
2. 盘点全部支撑数据集与代码产物；
3. 将每份数据集归入 **7 类访问路径之一**：`公开仓库（public repository）` / `受控访问（controlled access）` / `随文附表（within paper）` / `复用公开数据（reused public）` / `第三方受限（third-party restricted）` / `有正当理由的申请获取（justified request）` / `不适用（not applicable）`；
4. 先定仓库与持久化标识符策略（DOI / Accession Number / Git Release Tag），再动笔起草；
5. 建立「数据集 ↔ 精确位置/标识符 ↔ 许可协议」一对一映射，并列入正式数据集引用；
6. 执行 FAIR（可发现、可访问、可互操作、可重用）元数据自检；
7. **不可妥协红线**：
   - **严禁编造** DOI、登录号（Accession Number）、仓库名、许可协议、禁运期、伦理批件号或数据使用条款；缺失项标 `[待补充 / AUTHOR_INPUT_NEEDED]`；
   - **严禁写空泛的“数据按需提供（available upon request）”**，除非写明具体的法律、伦理、隐私、商业或第三方限制条款及申请路径。

---

## 四、原版深度参考手册按需加载路由（触发即调用 `load_skill` 读取全文）

| 触发场景 | 必须加载的 `reference` 路径 |
| :--- | :--- |
| 批量引文高频错误模式、DOI/页码漂移与报告措辞 | `nature-ref-verifier/references/common-patterns.md` |
| 多源检索 T1–T3 路由、去重引擎、检索式构造与 RIS/BibTeX 格式 | `nature-academic-search/static/core/routing-and-ops.md`、`nature-academic-search/references/source-tiers.md`、`nature-academic-search/references/search-strategy.md`、`nature-academic-search/references/dedup-engine.md`、`nature-academic-search/references/ris-bibtex-format.md` |
| 6 类检索子工作流详解（含 MeSH、格式转换、严格他引审计） | `nature-academic-search/references/workflows/wf1-multi-source-search.md`、`nature-academic-search/references/workflows/wf2-citation-verification.md`、`nature-academic-search/references/workflows/wf3-mesh-strategy.md`、`nature-academic-search/references/workflows/wf4-citation-file-mgmt.md`、`nature-academic-search/references/workflows/wf5-reference-mgmt.md`、`nature-academic-search/references/workflows/wf6-strict-other-citation-impact-audit.md` |
| Nature/CNS 支撑文献分段补引与保守分级标准 | `nature-citation/static/core/principles.md`、`nature-citation/static/core/workflow.md`、`nature-citation/references/search-strategy.md`、`journal-scope.md` |
| 数据/代码可用性声明模板、仓库选型与 FAIR 清单 | `nature-data/static/core/workflow.md`、`nature-data/references/statement-patterns.md`、`repository-and-identifiers.md`、`fair-metadata-checklist.md`、`chinese-author-alignment.md` |
