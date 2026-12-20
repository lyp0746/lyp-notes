---
name: build-wiki
description: 把 raw 原始素材（DeepSeek 网页版导出工具产出的对话 Markdown、网页、PDF 摘录）清洗去重、按内容命名归档，再编译成中文命名的 wiki 概念/实体/主题页与 output 报告（raw → wiki → output），并可用 Git 版本化。当用户要求「整理 raw」「重建 wiki/output」「把对话/网页加入知识库」或维护数学读书笔记库时使用。
---

# build-wiki：raw → 中文 wiki → output

把零散原始素材固化为结构化知识库的标准流程。适用于本 vault（数学读书笔记库，规范见 `AGENTS.md`）。

## 何时使用

- 用户往 `raw/` 放了新素材（DeepSeek 网页版导出工具产出的对话 Markdown、网页摘录、PDF 笔记），要求「整理 wiki 和 output」。
- 素材本身杂乱：含公式（KaTeX/MathJax）、思考过程、导出工具自带的统计脚注、**重叠分片**。
- 需要把知识组织成**中文命名**的概念页，让 Obsidian 图谱显示中文。
- 需要把成果纳入 Git 并推送到远程仓库。

## 总原则

1. **raw 是 source of truth**：清洗后按「学科 / 分支」归档，文件名体现内容（如 `微分拓扑导论-伴读.md`）。
2. **wiki 用中文命名**：概念、实体、主题全部中文；**一个概念一个文件**。
3. **索引用领域相关的中文名**（不要到处都叫 `索引.md`，会重名、图谱难分辨）：
   `总索引.md`（根）、`素材索引.md`（raw）、`知识索引.md`（wiki）、`概念索引.md`、`实体索引.md`、`主题索引.md`、`产出索引.md`。
4. **三层单向流动**：`raw/` → `wiki/` → `output/`。
5. **必经交叉链接**：每个 wiki 页用 `[[中文页名]]` 互连，并在「参考源」指向 raw 文件。
6. **frontmatter 五字段**：`title / tags / created / type / summary`（`type ∈ {fleeting, literature, permanent}`）。

## 输入格式

统一使用「DeepSeek 网页版导出工具」（自研 Playwright 脚本，逐轮抓取 `.ds-message` 下的用户消息与 AI 回复，绕过浏览器插件的轮数限制）产出的 Markdown，格式特征：

- `## 🧑 提问 N` / `## 🤖 回答 N` 成对出现；
- 回答内如有 `<details><summary>💭 思考过程</summary>…</details>`，是模型的内部推理（对应 DOM 里的 `ds-think-content`），**默认删掉**（见文末说明）；
- 文件末尾通常有一行导出工具自动生成的统计脚注（形如 `> 📊 统计：用户消息 N 条 · AI 消息 N 条 · 总计 N 条`），**清洗时一并删除**，不进入 raw 归档版本。

对应提示词模板（已验证有效，后续同类精读任务复用）：

> 本书从头开始，以节为单位解释所有内容，要求内容详细有发散性，遇到新概念详细解释，结尾有发散性提问，参考 NoteBook LM，直到我说"下一节"，继续推进。

## 步骤

### 1. 侦察素材

- 列出 `raw/` 全部文件，检查结构标记、是否重叠分片（大小递增/开头重复）。
- 统计「总块数 vs 唯一块数」判断重复率。

### 2. 清洗为干净 Markdown（+ 去重）

- 还原 KaTeX、**删除思考过程**（`<details>` 块）、**删除结尾统计脚注行**。
- 按「去空白文本」哈希去重，保留首次出现，顺序即原始顺序。
- 一键：`node scripts/clean-and-dedupe.mjs --in <目录> --out <文件>`（可选 `--user/--assistant` 指定标记正则；脚本自动识别 `<details>` 思考块和统计脚注行）。
- 脚本已内置导出伪影清理：`复制`/`下载` 按钮行、错位的代码块语言标签（`python`+`复制`+`下载`+\`\`\` → \`\`\`python）、markdown 形式的 `> 📊 统计…` 脚注。
- **纯 Markdown 输入不会被套用 HTML 清标签正则**（旧版会对 `<[^>]+>` 一刀切，误删 `$a<b$`、`<u,v>` 等正文，实测可丢失约 12% 内容）；只有确为 HTML 时才走 `turndown`/正则转换。
- 尽量一次性批量处理整批素材，避免多轮重复调用同一工具造成上下文重复计费。

### 3. 归档 raw（按章拆分 + 目录）

- 清洗后的整本先存为 `raw/<学科>/<分支>/<书名>/<书名>-伴读.md`（若为重叠分片，先合并去重）。
- **按章拆分**：`node scripts/split-raw.mjs --in <书名-伴读.md> --outdir <同名目录> --book thomas|axler|milnor|takagi|artin|klein|auto [--toc <书名-伴读.md>] [--dry-run]`；`auto` 是通用兜底（只认「第 N 章 / Chapter N / 附录 X」标题行），新书**不必先改代码**；章名或分节不准时，再在 `PRESETS` 里加专用 preset。
  - 产物：`书名-第NN章-内容.md`（每章一文件）+ `书名-伴读.md`（目录页，链向各章）。
  - 拆分**原样搬运轮次、不改正文**；拆完做一次「单体 vs 拆分」归一化比对，确认零损失（见“质量检查清单”）。
- 每个 raw 文件加 frontmatter（`type: literature`）。
- **去对话样板**：`node scripts/normalize-raw.mjs --dir <章节目录>`。精读导出中绝大多数轮次是「下一节 / 详解提问」这类无信息量的指令（正文全在回答里），该脚本删除 `## 提问 N` / `## 回答 N` 外壳、只留正文，有信息的提问保留为引用块（只动外壳、不动正文，可逆）。
- 若 wiki 里已有指向旧单体的锚点，运行 `node scripts/relink-raw.mjs --root <vault根> [--dry-run]` 自动改指到章节文件。

### 4. 编译 wiki（中文命名）

目录：`wiki/概念/`、`wiki/实体/`、`wiki/主题/`。

- **概念页**：中文文件名（`向量空间.md`、`若尔当形.md`），`type: permanent`。**必填结构**：`# 概念` → `## 定义` → `## 直观` → `## 核心要点` → `## 关键推导`（重要概念宜有，定义性概念可省）→ `## 典型例子` → `## 易错点` → `## 与其他概念的关系` → `## 深入问题` → `## 参考源`。目标信息密度 **≈2.5–4 KB/页**（不是一句话速查）。
  - `## 直观`：为什么这样定义、几何/物理图像（可取自 raw 的讲解或思考要点）。
  - `## 关键推导`：1–3 步核心推导思路（定理类概念尤其需要）。
  - `## 典型例子`：1–2 个最说明问题的算例（不必多，能落地即可）。
  - `## 易错点`：常见误区/陷阱（raw 每节末尾常有现成素材）。
  - `## 深入问题`：2–3 个开放问题，可从 raw 的“主动回忆问题 + 发散性提问”提炼。
- **参考源用标题锚点**：`- [[托马斯微积分-第05章-积分法#第5章 积分法 · 5.4 微积分基本定理]]`，直接跳到 raw 对应小节；跨多节时列多条。
- **拆分过粗的页**：一页塞多主题时拆成多个聚焦页，原页保留为**导航总览（hub）**并链向子页，以免打断已有 `[[链接]]`（例：`定积分的应用` → `旋转体体积` / `弧长与旋转曲面面积` / `功与流体压力` / `矩与质心` / `指数变化与可分离方程`）。
- **实体页**：人物、书籍（`谢尔顿·阿克斯勒.md`、`线性代数应该这样学.md`）。
- **主题页**：单书导读（`…-导读.md`）、**跨书桥接**（`导数与线性化：分析的共同语言.md`、`本征值与谱：从矩阵到数据.md` 等，把多本书的同源概念连起来，让图谱不再分片）、统一视角（`向量分析三大定理.md`）、参考表（`微积分符号表.md`）。
- 多本书可共存于同一 `wiki/概念/`，在 `知识索引.md` 按来源分组。
- 每个概念至少在「与其他概念的关系」链接 2–3 个邻居。

### 5. 生成 output

`output/` 下 3–5 篇中文报告：`…-章节地图.md`、`…-核心概念速查表.md`、`…-学习路线.md`、`…-复习卡.md`。`type: literature`，注明来源 wiki。

- **复习卡**由 raw 自动提取（分享/自测用）：`node scripts/build-review-cards.mjs --in <章节目录> --out output/<书>复习卡.md --title <书名> --link <书名-伴读> --tags "数学,微积分"`，抓取各章节的「主动回忆问题 / 发散性提问 / 发散性问题」。

### 6. 更新索引 + 大地图（领域相关中文名）

`总索引.md`、`素材索引.md`、`知识索引.md`、`概念索引.md`、`实体索引.md`、`主题索引.md`、`产出索引.md`，列出同层全部页面及一句话摘要。

- **地图自动维护**：编辑 `.pi/skills/build-wiki/map.config.json`（分支 / 书目 / 交叉主线的唯一来源），运行 `node scripts/update-map.mjs --vault .` → 自动生成 `数学大地图.canvas` 与 `数学大地图.md` 中 `<!-- MAP:AUTO:START/END -->` 之间的分支块（**概念清单自动从 `wiki/知识索引.md` 抓取**）；`--check` 只报告漂移（未登记的书 / 缺失文件）。
- 手写部分：§3「方法母题」表、§2 历史脉络等仍在 `数学大地图.md` 中人工维护；出现**跨分支联系**优先补 §3 表，系统性的在 `map.config.json` 的 `crosslines.files` 加桥接主题页并登记 [[主题索引]]。
- **对话 / 方法论素材**（与 AI 的对话）：原文放 `raw/数学/对话/`（Sider 导出可批量转为 `## 提问 N / ## 回答 N`），提炼成 `wiki/主题/…` 页并挂到地图。

### 7. 校验

- 一键：`node scripts/validate.mjs`（默认当前目录为 vault 根；代码围栏内的语法示例自动跳过），检查全部 `[[链接]]` 的**目标文件与标题锚点**、wiki 页五字段 frontmatter 与「参考源/相关」；有问题时退出码为 1。
- **提交前钩子**：`.githooks/pre-commit` 自动运行上述校验；用 `git config core.hooksPath .githooks` 启用（找不到 node 时自动跳过，不阻塞）。
- 人工复核：索引与目录内容一致。

### 8. 纳入 Git（可选）

```bash
git init -b main
git config core.quotepath false && git config core.autocrlf false
printf '* text=auto eol=lf\n' > .gitattributes
git add -A && git commit -m "初始化：数学读书笔记库"
git config core.hooksPath .githooks   # 启用 pre-commit 链接/锚点校验
git remote add origin <url> && git push -u origin main
```

Windows 下用 `D:\Git\cmd\git.exe`，注意 `safe.directory` 与中文路径（`core.quotepath=false`）。

首次已配置好远程，日常只需：

```bash
# 已完成一批整理后：提交 + 推送（缺一不可）
git add -A && git commit -m "..."
git push origin main          # ← 别忘这一步，否则 GitHub 不更新
# 确认已同步：git status 应显示 “up to date / ahead 0”
```

> 远程：`https://github.com/lyp0746/lyp-notes.git`（`git remote -v` 查看）。用 Windows git 时写成
> `/mnt/d/Git/cmd/git.exe push origin main`。

### 9. 生成 PDF 书（可选，配置驱动 / 可持续更新）

把 `数学大地图` + 交叉主线 + 各书导读编译成一本可分享的 PDF，**随读书库生长**：新增书籍后只要更新 `map.config.json` 与 `wiki/知识索引.md`，重跑即可刷新。

```bash
node .pi/skills/build-wiki/scripts/build-figures.mjs --vault .      # 先重生成插图（Graphviz）
node .pi/skills/build-wiki/scripts/build-book.mjs --vault .          # 再出 Markdown + PDF
node .pi/skills/build-wiki/scripts/build-book.mjs --vault . --md-only # 只出 Markdown
```

- 插图：`build-figures.mjs` 用 **Graphviz `dot`** 从 `map.config.json` / 主题页共现自动生成 `book/figures/*.svg`（Obsidian 查看）与 `*.pdf`（矢量嵌入 PDF 书稿）——概念网络、分支树、书↔主线二部图、五视角星图。新书/新概念一加，图自动更新。
  - **源格式与消费格式分离**：正文只写 `figures/*.svg`（Obsidian 可放大、可检索），`build-book.mjs` 编译前把 manifest 里的 `.svg` 一次性代换为 `.pdf` 再送 XeLaTeX，编译后删临时文件——不在正文维护两套链接。
  - **概念网络防拥挤**：主题页共现天然成「团」（一篇列 N 个概念就产生 N(N-1)/2 条边，全量 206 点/4222 边会糊成一团）。印刷版做 kNN 稀疏化（每点只留权重最高的 3 条边、边权重 ≥2，取并集 → 约 500 边），度数前 16 的枢纽概念加 `xlabel` 外置标签；全量边另出一张交互页 `book/figures/fig-network.html`（离线自包含：滚轮缩放、拖拽平移、悬停显示概念名、双击复位），浏览器打开即可逐簇查看。参数在 `NET` 常量里调。
- 排版：`book/nature.tex` 定义 Nature 风样式（配色、章节标题、页眉页脚、图注、封面 `\maketitle`）；`book/book.config.json` 控制书名/副标题/作者（作者改为真实署名）/部分结构。

- 数据源：`book/book.config.json`（书名/副标题/部分结构）+ `map.config.json`（分支/书目/交叉主线）+ `wiki/知识索引.md`（概念清单）。
- 合成书稿 `book/数学地图.md` 后用 **Pandoc + XeLaTeX** 转 PDF：`documentclass=book`、`CJKmainfont=SimSun`、`mainfont=Cambria`（Windows 自带、覆盖箭头/符号）。
- 脚本自动做 Obsidian → Pandoc 清洗：去 frontmatter/mermaid/canvas 嵌入、把 `[[双链]]` 降为纯文本、处理 callout 与缺字符号。
- 新增一本书 = 在 `map.config.json` 加书 + 写 `wiki/主题/<书名>-导读.md` + 在 `wiki/知识索引.md` 加概念清单；重跑即出现在 PDF 的「各书导读」「分支与概念清单」中。
- 换书/换主题：改 `book/book.config.json` 的 `parts`（`map` / `crosslines` / `bookGuides` / `branchIndex` / `file`）。

## 接入一本新书（TL;DR）

### 一条指令归位（机械步骤全自动）

```bash
node .pi/skills/build-wiki/scripts/ingest.mjs --in <导出文件|目录> --title <书名> --key <ASCII短键> --branch <分支id>
# 例：node .pi/skills/build-wiki/scripts/ingest.mjs --in raw/_inbox/xxx.md --title 拓扑学基础 --key TOP --branch geo
# 先看计划不动文件：加 --dry-run ；输入已是清洗好的单体：--split none
```

它按顺序串起：清洗去重 → 按章拆分（默认 `--book auto` 通用章检测，新书无需改代码）→ 归一化去样板 → 登记 `raw/素材索引.md`（该分支段末尾）→ 登记 `wiki/知识索引.md`（新增 `## 分支（[[书名]]）` 段）→ 登记 `map.config.json` 书目 → 重建 Canvas 与插图 → 校验 wikilink。**语义层仍归人**：写 `wiki/主题/<书名>-导读.md`、提炼概念页并填进知识索引那一段（脚本结尾会列出这些待办）。

- `--key` 缺省则不登记地图（地图/插图节点需要 ASCII 短键）；`--force-map` 允许先登记、后补导读页；`--no-figures` 跳过 Graphviz；`--book` 追加编译 PDF 书稿；`--rawbranch` 覆盖 raw 目录名推断。
- `--prepared` 用于**输入已是整理好的章节 md**（`pdf-prep.py` / `pdf-merge.py` 的产物）：跳过对话清洗与按章拆分，直接拷贝到 `raw/数学/<分支>/<书名>/`、生成伴读索引、登记索引与地图。
- 若 `auto` 拆分不准（章名缺失、特殊分节），在 `split-raw.mjs` 的 `PRESETS` 加专用 preset，再用 `--split <name>` 重拆。
- 脚本幂等：索引/config 已有该书条目时跳过登记，可重复运行。

### 只有 PDF、没有对话导出时（扫描书 / 公式失真）

网页端长对话不可用后，改用「**一页一块**」：整本 PDF 拆成逐页图片，每页单独喂多模态模型转录，天然不撞上下文上限。

> **Python 环境（强制）**：本 skill 的 `.py` 脚本一律用 `D:\0_Code\Iris Series\.venv\Scripts\python.exe` 运行，**不用** msys2 的 `D:\msys64\ucrt64\bin\python.exe`（那是系统环境，属外部托管，不得装包）。
> 下面的命令已写全该前缀；**不要**用系统 Python 或 `python` 裸命令执行本 skill 的脚本。
> 该 venv 已具备 `pypdf`、`pymupdf`、`pymupdf4llm`、`beautifulsoup4`；缺包时只向这个 venv 装（`.venv\Scripts\python.exe -m pip install …`），不向系统 Python 装。

```bash
# 1. 拆章 + 抽文本层 + 逐页转图（书签驱动，零猜测；--only 2 可只做某章）
& "D:\0_Code\Iris Series\.venv\Scripts\python.exe" -X utf8 .pi/skills/build-wiki/scripts/pdf-prep.py --in <书名>.pdf --mode both --outdir raw/_inbox/<书名>
#    产物：text/（文本层，公式失真，仅作兜底与核对）、pages/chNN/p-*.png（转录用）、
#          manifest.json（章节页码/字数/页图数）、TRANSCRIBE.md（每页请求模板）
# 2. 按 TRANSCRIBE.md 逐页转录，结果存为 pages/chNN/p-010.md（与页图同名）
# 3. 合成章节 md（缺页可用 --fill-text 用文本层补并标 〔文本层〕）
& "D:\0_Code\Iris Series\.venv\Scripts\python.exe" -X utf8 .pi/skills/build-wiki/scripts/pdf-merge.py --dir raw/_inbox/<书名> --fill-text
# 4. 归位
node .pi/skills/build-wiki/scripts/ingest.mjs --in raw/_inbox/<书名>/text --title <书名> --prepared --key <短键> --branch <分支id>
```

- 章界来自 PDF 原生书签（`第Ⅰ章`/`第一章`/`Chapter N`/`附录`），无书签时脚本报错退出，需人工标定页码。
- 页眉/页脚**按章**取样识别（奇偶页页眉分别是书名与章名，整本混采会漏检），只剥每页首尾两行，正文中间一行不动。
- 页眉页脚识别可能误伤：`--no-clean` 关闭自动剥离，`--layout` 用 `pdftotext -layout` 保留版式。
- 纯扫描页（无文本层）**不留空壳文件**：`chars=0` 的章节只出页图，必须转录；`pdf-merge` 对零转录章节直接跳过，不会用空壳覆盖已有人工稿。
- **整本扫描的书先评估再动手**：逐页 `get_text()` 全为 0、页图只有 982×1434（≈150 dpi）这类扫描件（例：《微积分入门》Ⅰ/Ⅱ，233 + 242 页），`tesseract -l chi_sim` 只能认出中文正文，分式与上下标基本报废（实测一页里 `lim 1/an`、`a(1/a)` 全糊）。这类书**不要**走文本层路线，需等高清扫描或多模态逐页转录；否则宁可不入本库。
- **PDF 文本层转录的书必须补讲解层**：转录只有原文，没有「逐节讲解 / 新概念详解 / 发散性提问」，按 AGENTS.md 的「逐节详解模式」在章节文件末尾追加 `# AI 讲解层 · 逐节详解（非原文）`，复习卡才有东西可抓。
- 依赖：`pypdf`（书签）、`pdftotext`/`pdftoppm`（poppler，随 MiKTeX/TeXLive 或单独安装）。

**降级路线（手上没有多模态模型，只能吃文本层）**：跳过第 2 步，用 `pdf-pages-md.py` 按页生成逐页稿再合并。

```bash
& "D:\0_Code\Iris Series\.venv\Scripts\python.exe" -X utf8 .pi/skills/build-wiki/scripts/pdf-pages-md.py --dir raw/_inbox/<书名> [--force]
& "D:\0_Code\Iris Series\.venv\Scripts\python.exe" -X utf8 .pi/skills/build-wiki/scripts/pdf-merge.py --dir raw/_inbox/<书名> --label 文本层
node .pi/skills/build-wiki/scripts/ingest.mjs --in raw/_inbox/<书名>/text --title <书名> --prepared --key <短键> --branch <分支id> --rawbranch <raw子目录>
```

- `pdf-pages-md.py` 保留 `-layout` 缩进：正文行原样输出，连续公式碎片收进 ```text 代码块（分式、上下标靠空格对齐，破坏缩进就失去对照价值）。
- 公式里的 `〓` 是结构符号（分数线、大括号）丢失后的占位，页首注释会标出缺失处数并指向同名页图；正文可靠，公式需在合并后重排为 LaTeX（页图仅作本地临时参照）。
- 页眉比对前要折叠连续空格（`-layout` 的填充宽度每页不同），否则同一页眉每页都被当成新行留下。
- 入库后 `pages/` **不入库、也不长期保留**：书目录里只留 `-伴读.md` 与 `-第NN章-*.md`，与其他书结构一致；如需临时核对版面，可放本地 `attachments/<书名>/pages/`（已 gitignore，可随时删除）。章节正文的公式一律重排为 LaTeX，**不写**指向 `attachments/` 页图的路径。PDF 原件可删，`source` 字段保留文件名作来源记录。

### 手工分步（需要逐段控制时）

```bash
# 0. 素材放入 raw/_inbox/（或分片目录）
# 1. 清洗去重（删思考/脚注/导出伪影，纯 Markdown 不碰 < >）
node .pi/skills/build-wiki/scripts/clean-and-dedupe.mjs --in raw/_inbox --out "raw/数学/<分支>/<书名>/<书名>-伴读.md"
# 2. 按章拆分 + 生成目录（先用 --book auto 试，不准再加专用 preset）
node .pi/skills/build-wiki/scripts/split-raw.mjs --in "raw/数学/<分支>/<书名>/<书名>-伴读.md" \
     --outdir "raw/数学/<分支>/<书名>" --book auto --toc "raw/数学/<分支>/<书名>/<书名>-伴读.md"
# 3. 去掉「下一节 / 详解提问」等对话样板，只留正文
node .pi/skills/build-wiki/scripts/normalize-raw.mjs --dir "raw/数学/<分支>/<书名>"
# 4. 若有旧单体锚点，改指到章节文件
node .pi/skills/build-wiki/scripts/relink-raw.mjs --root .
# 5. 编译 wiki 概念/实体/主题页（结构见第 4 步）；方法论类另存 raw/数学/方法论 + wiki/主题/…方法论
# 6. 生成 output（章节地图 / 速查表 / 学习路线 / 复习卡）
node .pi/skills/build-wiki/scripts/build-review-cards.mjs --in "raw/数学/<分支>/<书名>" \
     --out "output/<书>复习卡.md" --title "<书>" --link "<书名>-伴读" --tags "数学,<分支>"
# 7. 更新索引；编辑 map.config.json 后自动重建地图与 Canvas
node .pi/skills/build-wiki/scripts/update-map.mjs --vault .
# 8. 运行校验
node .pi/skills/build-wiki/scripts/validate.mjs
# 9. （可选）重新生成 PDF 书
node .pi/skills/build-wiki/scripts/build-book.mjs --vault .
# 10. 提交；pre-commit 会自动校验
# 11. 推送（别忘了，否则 GitHub 仍是旧版）
git add -A && git commit -m "..." && git push origin main
```

## 命名与规范速查

- 文件：中文；概念一个概念一个文件；**索引用领域相关中文名**。
- 标签：领域标签（`数学`、`线性代数`、`拓扑`…）+ 具体主题标签；不自创领域标签。
- 术语统一：同一概念只用一个写法（如统一用「本征值」）。
- 不使用 Daily Notes / 日记。

## 质量检查清单

- [ ] raw 无重复块、无思考过程、无统计脚注，且**已按章拆分为 `书名-第NN章-*.md` 并有 `书名-伴读.md` 目录**；已去除「下一节/详解提问」样板外壳；拆分前后正文归一化比对零损失。
- [ ] wiki 文件名全中文；每个概念 ≥ 2 条 `[[链接]]`。
- [ ] 概念页含 `定义/直观/核心要点/关键推导/典型例子/易错点/关系/深入问题/参考源`，信息密度 ≈2.5–4 KB/页。
- [ ] 每个 wiki 页有完整五字段 frontmatter 与「参考源」；参考源用**标题锚点**指向 raw 章节文件。
- [ ] output 报告链接回 wiki，且含**复习卡**（自动提取自 raw 问题清单）。
- [ ] 主题层有**跨书桥接**页，避免图谱分成互不连通的团。
- [ ] [[数学大地图]] 与 `数学大地图.canvas` 已更新：新书挂在对应分支，跨分支联系进了「方法母题」表或「交叉主线」；Canvas id 唯一、边不悬空。
- [ ] 所有索引（`总索引`/`素材索引`/`知识索引`/`概念索引`/`实体索引`/`主题索引`/`产出索引`）与目录一致。
- [ ] `validate.mjs` 通过：目标文件、标题锚点、frontmatter 全部 0 错。
- [ ] 如启用 Git：工作区干净、远程已同步、pre-commit 钩子生效。

## 关于「思考过程」

- 它是模型的内部推理（对应 DOM 中 `ds-think-content`），**通常与最终回答重复**，且可能含未完成/被推翻的推测，属于噪声。
- 但**并非完全没有信息**：偶尔包含有价值的直观、备选思路或"为什么这样定义"的动机。
- 默认处理：**raw 里删掉思考、只留正式回答**（更干净、可检索）。若某段思考确有价值，可将其要点并入对应 wiki 概念页的「直观」段落，而不是原样保留。

## 目录结构

```
README.md / 数学大地图.md / 数学大地图.canvas / 总索引.md / AGENTS.md
raw/素材索引.md
raw/<学科>/<分支>/<书名>/{书名-伴读.md, 书名-第NN章-内容.md}
wiki/知识索引.md + 概念/ 实体/ 主题/（各含 *索引.md）
output/产出索引.md + {章节地图, 核心概念速查表, 学习路线, 复习卡}
book/book.config.json + {前言.md, 图版.md, nature.tex, _meta.tex, figures/*.svg|*.pdf, 数学地图.md, 数学地图.pdf}
templates/{读书笔记模板,概念笔记模板}.md
.githooks/pre-commit
.pi/skills/build-wiki/SKILL.md
.pi/skills/build-wiki/map.config.json   # 地图数据源（分支/书目/交叉主线）
.pi/skills/build-wiki/scripts/{clean-and-dedupe,split-raw,normalize-raw,relink-raw,build-review-cards,update-map,validate,build-book,ingest}.mjs
.pi/skills/build-wiki/scripts/{pdf-prep,pdf-merge}.py   # PDF → 逐页图/文本层 → 章节 md
```