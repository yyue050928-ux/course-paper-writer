# Course Paper Writer — 面向大学生的课程论文 · 实验报告 · 课程设计协作 Agent

面向高校学生（文/理/工/医/经管全学科）的**结课论文、实验报告、课程设计报告**开源写作工作台。  
支持 **原生桌面客户端（PyWebView，Windows / macOS 双击即用）**、**公网多用户 Web 部署（Docker Compose）** 与 **命令行终端 CLI**「一源三端」。

## 产品宣传片（v0.4.9 · 45s 全流程演示）

<p align="center">
  <a href="https://github.com/yyue050928-ux/course-paper-writer/releases/download/v0.4.9/CoursePaperWriter-v0.4.9-promo.mp4" title="点击观看/下载 45 秒 1080p 完整有声宣传片">
    <img src="docs/assets/promo-preview.webp" alt="Course Paper Writer v0.4.9 产品宣传片动态预览" width="100%" />
  </a>
</p>

<p align="center">
  <a href="https://github.com/yyue050928-ux/course-paper-writer/releases/download/v0.4.9/CoursePaperWriter-v0.4.9-promo.mp4"><strong>▶ 下载 / 观看 45 秒 1080p 完整有声宣传片（MP4）</strong></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/yyue050928-ux/course-paper-writer/releases/tag/v0.4.9">前往 v0.4.9 Release 下载桌面客户端</a>
</p>

> 全片导览：`00:00` 暖羊皮纸工作台亮相 → `00:10` **v0.4.9 三步显式立项引导**（学科分流 / 写作场景 / 课件与教材锚定）→ `00:18` **科研绘图选项卡**（16 类图型 × 12 种视觉风格 × 14 套色盲安全配色）→ `00:27` KaTeX 公式与 Python 沙箱多面板实算出图 → `00:33` 四道审校门禁、多源引文核验与原生 Word / 答辩 PPT 闭环交付。

### 核心特性
- **开写前学科分流 + 双层 11 技能工作流（v0.2 全面升级）**：创作前先确认课程所属**学科大类（工科 / 理科 / 经管社科 / 文史哲法 / 医农交叉）**自动切换写作范式、图表策略与审校基准；内置 4 大主场景（结课论文 / 实验报告 / 课程设计 / 润色答辩）+ 7 大跨场景专项能力（**文献精读卡**、**数据剖析与多面板科研绘图**、**学术架构与机理示意图**、**数学建模拆题与模型决策**、**多源引文字段核验**、**反防御主文精炼与去 AI 味**、**三视角盲审与 12 轴法医一致性终审**）；
- **暖羊皮纸极简工作台（v0.3 全面焕新）**：暖羊皮纸（`#FAF9F5`）· 暖陶土（`#D97757`）· 暖炭黑（`#141413`）极简三栏界面，Windows 原生无边框一体化窗口控件，配顶部六阶段门禁进度轨、对话栏思考强度胶囊滑块（`关 / 低 / 中 / 高`）、学科大类选择器与右侧「写作进度与生成文件」面板，原生渲染 **Markdown + KaTeX 数学公式 + Mermaid 架构图**；
- **零命令行门槛的界面内模型配置与桌面本地官方 CLI 接入（v0.4 新增）**：支持 **API Key 模式**（一键预设 DeepSeek / 通义千问 Qwen / Kimi / 智谱 GLM / 硅基流动 / OpenAI 及自定义兼容接口，实时测试连通性）与 **本地官方 CLI 模式（仅桌面版开放）**，安全调用本机已登录的官方 **OpenAI Codex CLI（`codex`）**、**Google Antigravity CLI（`agy`）** 或 **豆包 CLI（`doubao`）**，通过独立会话沙箱与内置本地工具桥接挂载全部写作工具，不读取或代理任何账号凭证；支持对话输入栏下方快速切换模型与审批模式；
- **双重交互确认**：支持 `逐步确认 / 平衡审批 / 自动模式` 三档切换；执行 Python 计算绘图、文档/PPTX 覆盖导出前弹出审批卡片，学科确认/大纲/分章节点弹出里程碑确认卡片，单条 SSE 流内实时挂起与恢复；
- **先剖析后出图 + 矢量多面板 + 可编辑答辩 PPT**：`profile_dataset` 拦截小样本均值柱/双 Y 轴/饼图；沙箱内置 `cpw_plot_style` 自动匹配中文字体、期刊尺寸预设、对齐 `(a)/(b)` 子图标签、灰度校验与布局 QA；`verify_references` 多源字段核验引文；`export_defense_pptx` 直出 16:9 可编辑答辩 `.pptx`（嵌真图、写演讲备注并做 XML QA 自检）；
- **学术诚信与零幻觉底线**：文献源自 OpenAlex / CrossRef(DOI 核验) / arXiv，实验数据处理强制走 Python 沙箱（桌面打包版内嵌 Python + NumPy + Matplotlib），导出自动执行占位符/LaTeX 引用/隐私/AI 套话预检，缺失实测值统一记入右侧「待补占位符清单」绝不编造。

---

## 目录结构

```text
course-paper-writer/
├── 启动桌面版.bat                     # Windows 源码一键双击启动原生桌面窗口
├── pyproject.toml                     # Python 后端、桌面客户端与 CLI 入口
├── .env.example                       # LLM、JWT 与 Docker 沙箱配置模板
├── prompts/                           # 主路由提示词 + 4 主场景 + 7 专项 Skill
├── schemas/                           # 11 个工具契约 + SessionState 一致性账本 Schema
├── src/course_paper_writer/
│   ├── desktop.py                     # PyWebView 原生桌面窗口（Edge WebView2 / WKWebView）
│   ├── cli_backend.py                 # 桌面版安全官方 CLI 子进程调度（Codex / Antigravity / 豆包）
│   ├── mcp_bridge.py                  # 本地 stdio MCP 服务（为官方 CLI 暴露 10 项学术工具）
│   ├── auth.py                        # 多用户 PBKDF2/JWT 与用户隔离模型配置
│   ├── state.py                       # 多租户 SessionState + SQLite 持久化
│   ├── approval.py                    # 三档审批策略引擎（strict / confirm / auto）
│   ├── agent.py                       # 流式 Tool-Calling 循环 + 审批/步骤确认钩子
│   ├── server/
│   │   ├── broker.py                  # SSE 异步挂起/恢复审批注册表
│   │   └── api.py                     # FastAPI REST + SSE + 模型设置接口（兼静态托管前端）
│   ├── tools/                         # file_parser / academic_search / web_search / python_sandbox / exporter
│   ├── theme.py / tui.py / cli.py     # Codex 风格交互式终端 CLI
├── frontend/                          # React 19 + TypeScript + Vite + Tailwind CSS v4 前端工程
├── packaging/                         # PyInstaller Spec、应用图标生成器与 Inno Setup 安装包脚本
├── scripts/build_desktop.py           # 本地一键构建桌面客户端与安装包
├── .github/workflows/release-desktop.yml  # GitHub Actions 自动构建 Win/macOS 安装包并发布 Release
├── docker/                            # 无网 Python 沙箱镜像 + 多阶段后端容器 + Compose 编排
└── tests/                             # 核心引擎 + 服务端鉴权/隔离/设置/SSE 审批 + 工作流 + 桌面端测试
```

---

## 快速上手

### 方式 1：普通本科生直接用桌面客户端（推荐）

- **从 GitHub Releases 下载安装包**：
  - Windows：下载 `CoursePaperWriter-Setup-Windows-x64-*.exe`（或便携版 `.zip`），双击打开即可进入暖羊皮纸工作台；
  - macOS：下载 `CoursePaperWriter-macOS-arm64-*.dmg`，拖入 Applications 后打开。
- **首次使用**：点击左侧栏 **「模型设置」**，选择 **API Key 模式**（如 DeepSeek / 通义千问 / Kimi / OpenAI，粘贴 API Key 保存并测试），或切换到 **本地官方 CLI** 直接连接本机已登录的 `codex` / `agy` / `doubao` 即可开始正式写作。

### 方式 2：从源码本地启动桌面客户端

```powershell
# 1. 创建虚拟环境并安装完整依赖（含桌面端 PyWebView）
python -m venv .venv --system-site-packages
.\.venv\Scripts\python.exe -m pip install -e ".[docs,science,desktop,dev]"

# 2. 构建前端界面
cd frontend
npm install
npm run build
cd ..

# 3. 启动原生桌面窗口（或直接双击根目录「启动桌面版.bat」）
.\.venv\Scripts\course-paper-desktop.exe
```

### 方式 3：公网 Web 多用户部署（Docker Compose）

```bash
Copy-Item .env.example .env   # 填入服务器配置与 32+ 位随机 JWT_SECRET
docker compose -f docker/docker-compose.yml build
docker compose -f docker/docker-compose.yml up -d app
```

### 方式 4：开发者终端 CLI 模式

```powershell
.\.venv\Scripts\course-paper-writer.exe          # 启动 Codex 风格交互式终端 Agent
```

---

## 本地打包与 GitHub Releases 自动发布

- **本地构建桌面包（Windows / macOS）**：
  ```powershell
  .\.venv\Scripts\python.exe -m pip install -e ".[docs,science,desktop,packaging]"
  .\.venv\Scripts\python.exe scripts/build_desktop.py --installer --version 0.4.9
  ```
- **GitHub 自动发布安装包**：推送版本标签即可自动触发 `.github/workflows/release-desktop.yml`，构建并上传 Windows `.exe` 安装包与 macOS `.dmg` 到 GitHub Releases：
  ```bash
  git tag v0.4.9
  git push origin v0.4.9
  ```

---

## 运行自动化测试

```powershell
.\.venv\Scripts\pytest.exe -v
```

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源，欢迎高校同学、社团与开发者自由使用、二次开发与部署。
