---
name: paper-to-slides
description: 将一篇科研论文组织成可编辑学术 PPT（PPTX）并输出结构化笔记。按论文自身章节顺序建页、把研究问题/数据/方法/结论/局限写入字段化内容、为每条关键结论保留页级证据锚点（页码·段落·图表）、为每页生成讲稿备注，并用 office-renderer 渲染真实 PDF/PNG 预览，最终写 result.json。触发词：把论文做成 PPT、文献总结幻灯片、论文结构化笔记、论文做成 slides、make slides from paper、paper to pptx、organize paper into slides、literature structured notes、文献阅读笔记、章节对齐笔记、证据回链笔记。
---

# paper-to-slides：章节对齐、逐条回源的结构化笔记 + 可编辑 PPT

## 聚焦的问题（只做一件事，做透）

基础 Agent 读论文常犯四类错：**套通用摘要模板（对不上）、漏掉让结论成立的前提（留不住）、给笼统出处（找不回）、产出不可复用（用不上）**。本 Skill 的**唯一突破方向是「来源回链（证据链接）」**：让每一条关键笔记都能回到原文的具体**章节、段落、页码或图表**，而不是只给一个笼统出处。

- 章节对齐（对得上）是回链的**骨架**——先按论文自己的章节顺序切分，锚点才有稳定坐标；
- 字段抽取（留得住）与可编辑产出（用得上）是回链的**载体**——每条字段、每条论断都带锚点。

因此不做完整"文献总结系统"，只做"**按原文章节组织、每条回源、可继续编辑**"的最小成果。

## 目标四原则

1. **对得上**：笔记骨架与论文自身章节顺序一致，不套「引言/方法/结果」通用模板；保留章节间承接关系。
2. **留得住**：研究问题、数据、方法条件、主要发现、局限都被记录，尤其写清让结论成立的前提（数据规模、假设、参数、近似、适用范围）。
3. **找得回**：每条关键论断带证据锚点，指向原文页码、段落、图/表/公式；锚点粒度与可核验性匹配。
4. **用得上**：产出可编辑 .pptx、Markdown 笔记、字段化 JSON，可检索、可比较、可继续加工。

## 触发条件

- 用户要求把论文做成 PPT / slides / 讲义 / 文献汇报。
- 用户要求对论文做结构化笔记、章节对齐、证据回链。
- 输入是一个 PDF +（可选）任务说明，需要「给论文、出笔记/幻灯片」。

## 输入（运行时，事实依据以实际文件为准）

- `/input/case.json`：案例规格，含 `case_id`、任务要求、论文材料路径、`output_contract`（result.json 必须包含的字段）。
- `/input/task.md`：题目任务说明（若存在）。
- 论文材料：PDF（路径由 case.json 指定）；扫描件用 ocr-tool。
- **必须读取实际文件内容**，不得依据文件名或领域标签臆造内容。PDF 解析拿到的是原始 PDF，没有预抽取答案层。

## 输出（写入 `/app/output/`，工作目录 `/app/work/`）

| 文件 | 内容 |
|---|---|
| `slides.json` | 结构化内容：章节要点、字段、证据锚点、讲稿 |
| `paper_notes.md` | Markdown 版结构化笔记（章节对齐 + 证据回链） |
| `slides.pptx` | 可编辑学术 PPT（16:9，讲稿备注 + 证据页脚） |
| `slides.pdf` | 由 PPTX 真实渲染的 PDF 预览 |
| `slides_preview/page-XX.png` | 每页 PNG 预览（供检查） |
| `result.json` | `case_id` + 全部 `output_contract` 字段 + 状态/来源/不确定性/自检/锚点校验/变更记录 |
| `run_manifest.json` | 可复现清单：命令、输入、产物、脚本、时间戳 |

## 工作流

### Phase 0 — 读取输入与边界
1. 读 `/input/case.json`：取 `case_id`、`output_contract`、论文路径、任务要求。
2. 读 `/input/task.md`（若有）。
3. 明确哪些字段可由机器判定、哪些必须人工确认；把「未报告 / 无法判断 / 材料冲突」作为合法结果。

### Phase 1 — 提取原文（带页码）
运行 `scripts/extract_pdf.py <paper.pdf> --out /app/work/paper_text.json`，得到每页文本与页号。
- 文本层缺失（扫描件）→ ocr-tool，标注 `ocr: true` 与置信度；失败则 `unable`。
- 加密 / 权限受限 → 记录错误，产出「无法判断」状态，不编造。

### Phase 2 — 章节对齐（对得上）
按论文**自身**章节切分（标题、编号、先后顺序），不套模板。每章至少一页，`section` 字段写论文原文章节名；在 `speaker_notes` 里用一句保留承接（上一章→本章为什么→下一章）。识别不出的章节如实标注 `section: "未识别"`。

### Phase 3 — 字段抽取（留得住）
对每章提取：目的、方法条件、数据、主要结果、结论与局限。`slides.json` 的 `summary` 必须含：`research_question`、`data`、`methods`、`key_finding`、`contribution`、`scope`。

两条硬规则：

1. **逐字纪律（结果正确性）**：数值、单位、变量名、方法条件**逐字复制自原文**，不得四舍五入、单位换算、改名或意译。拿不准就回 `paper_text.json` 查原文；查不到就标 `unreported`，绝不猜一个数。
2. **前提条件（留得住）**：每个关键结果 bullet 都要写 `premise`——让该结论成立的前提（数据规模、模型假设、参数、近似、适用范围）。基础 Agent 最常漏这一项。

### Phase 4 — 证据锚点（找得回，核心）
每条关键论断附锚点，格式（见 FIELD_DICTIONARY.md）：

```
{页码}{段落}{图表/公式}，例如：p.3¶2 · Fig.1 · "42.7 kJ/mol"
```

锚点必须指向真实对应位置；无法定位的写 `anchor: null`，**不硬编页码**。短引必须**逐字来自 `extract_pdf.py` 输出的原文**（便于校验），不得改写。

写完锚点后做一次**校验并修正**：

```
python scripts/verify_anchors.py --slides /app/work/slides.json --text /app/work/paper_text.json --out /app/work/verification.json
```

读 `verification.json`：对 `page_missing` / `quote_mismatch` 的条目，在 `paper_text.json` 里**重新定位**该论断的真实页/段，改锚点；确实定位不到的，降级为 `anchor: null` + `evidence_status: "unreported"`。`section_coverage.missing_elements` 缺失的要素，回到原文补齐对应字段或章节页。

### Phase 5 — 生成可编辑 PPTX 与预览
运行 `scripts/build_ppt.py --case /input/case.json --slides /app/work/slides.json --out /app/output --verify /app/work/verification.json`：
1. 生成可编辑 `.pptx`（标准占位符文本，PowerPoint/WPS 可编辑）。
2. 每页写讲稿备注（speaker notes）。
3. 页脚写证据锚点。
4. 用 office-renderer（LibreOffice headless）把 `.pptx` 渲染为 `.pdf`，再转 `slides_preview/*.png`。
5. 渲染失败如实记录：仍交付 `slides.json` + `paper_notes.md` + `result.json`，`.pptx` 标记「未渲染预览」。

### Phase 6 — 写 result.json、自检与可复现清单
`build_ppt.py` 读取 `output_contract`，把结果映射到全部字段，并附加：`status`、`sources`、`uncertainty`、`self_check`、`anchor_verification`、`section_coverage`、`artifacts`、`change_records`；同时写 `run_manifest.json`（命令、输入、产物、时间戳）供独立复现。

## 证据锚点格式（详见 FIELD_DICTIONARY.md）

锚点 = 页码 + 段落 + 图表/公式 + 可选原文短引，用 `·` 分隔，短引用引号。示例：
`p.3¶2 · Fig.1 · "The activation energy is 42.7 kJ/mol"`

## 诚实规则（轻量，不增加抽取负担）

- 每条论断带 `evidence_status`：`reported` / `inferred` / `unreported` / `uncertain` / `missing`。
- `reported`、`inferred` 必须有锚点；`unreported` 必须 `anchor: null` 且**不写成事实**。
- 数值、变量、方法条件、数据集与原文不符：宁可不写或标「未报告」，不可臆造。

## 依赖与安装

- Python 3（scientific-python 工具）；`python-pptx`、`pypdf`（或 `pdfplumber`）。
- 渲染预览需要 office-renderer（LibreOffice headless）+ pdftoppm；缺省则只产出可编辑 PPTX，不产出预览，并在 result.json 标注。
- 安装：`pip install python-pptx pypdf`。

## 异常处理

| 情况 | 处置 |
|---|---|
| 扫描件无文本层 | ocr-tool，标注 `ocr: true` 与置信度；失败则 `unable` |
| 加密/权限受限 PDF | 记录错误，产出 `unable` + 原因，不编造 |
| 双栏错序/页眉页脚噪声 | 按页提取后按段重排，噪声段标注跳过 |
| 图表/公式缺失 | 锚点写 `Fig/公式 缺失`，`evidence_status: missing` |
| 超长论文 | 按章节分块处理，逐块写 slides.json，再合并 |
| 非中文论文 | 保留原文，讲稿可中文，锚点与原文一致 |
| `python-pptx` 缺失 | 仍产出 slides.json / paper_notes.md / result.json，`.pptx` 标注「未生成」 |
| `office-renderer` 缺失 | 产出可编辑 `.pptx`，`.pdf`/`.png` 标注「未渲染」 |

## 最小调用示例（示意，非正式案例）

```
# 输入 /input/case.json（示意）
{"case_id":"demo","output_contract":["research_question","methods","findings","limitations","evidence"],"paper_path":"/input/paper.pdf"}

# 1) 提取
python scripts/extract_pdf.py /input/paper.pdf --out /app/work/paper_text.json
# 2) Agent 读原文，产出 slides.json（示意片段，标明为示例）
# 3) 校验锚点与覆盖，修正后生成
python scripts/verify_anchors.py --slides /app/work/slides.json --text /app/work/paper_text.json --out /app/work/verification.json
python scripts/build_ppt.py --case /input/case.json --slides /app/work/slides.json --out /app/output --verify /app/work/verification.json
```

示意输出（标明为示例，非正式案例结果）：

```
/app/output/slides.pptx        # 可编辑学术 PPT
/app/output/slides.pdf         # 渲染预览
/app/output/slides_preview/page-01.png
/app/output/result.json        # {"case_id":"demo","status":"success",...}
```

## 自检清单（交付前逐项确认）

- [ ] 每章至少一页，`section` 用原文章节名，顺序一致，含章节承接（对得上）
- [ ] 研究问题/数据/方法/发现/局限齐全，前提条件已写明（留得住）
- [ ] 每条论断有 `evidence_status` 与锚点；`reported`/`inferred` 必有锚点，`unreported` 为 null 且未写成事实（找得回）
- [ ] 已跑 `verify_anchors.py`，`page_missing`/`quote_mismatch` 已修正或降级，缺失要素已补齐
- [ ] .pptx 可编辑，讲稿备注已写入（用得上）
- [ ] 渲染预览存在且与 .pptx 一致；缺预览已标注
- [ ] result.json 含 case_id、全部 output_contract 字段、`self_check`、`anchor_verification`、`section_coverage`；`run_manifest.json` 已生成
- [ ] 未编造任何测试成绩、正式案例答案或运行日志
