---
name: paper-translate-audited
description: >
  把科研文献翻译为可复核的双语对照结果：抽术语建表并全篇锁定译名，按语义边界分段
  （seg_id 与原文一一对应），分段翻译携带上下文与锁定术语，译后由三个确定性脚本核验
  术语一致、数字/单位/公式/图表/引用守恒与段落对齐，输出双语对照、术语表、证据定位与
  低置信清单。Use when: 任务要求翻译科研论文/技术报告的标题、摘要、正文、图注、表头、
  公式或参考文献，且需要双语对照、术语一致、页码/段号定位与未确定项清单。NOT for:
  只做大意概括或改写、生成或编辑 PDF、单一术语查询、不涉及翻译的纯阅读问答。
version: 1.0.0
---

# 文献翻译（深度工具 + 严格校验）

## 1. 触发条件与适用边界

**使用**：输入含科研文献材料（PDF 或文本）且任务要求翻译，或要求术语表、双语对照、
证据定位、译文核验中的任意组合。
**不使用**：只写大意/改写；编辑生成 PDF；纯术语查询；不涉及翻译的阅读问答。
**四个硬指标**（术语稳/段落全/关系准/可核验）：

- 术语稳：标题、摘要、正文、图注、结论中同一术语始终用同一译名。译名落在 `glossary.json`，
  翻译全程只允许锁定译名，译后由 `term_consistency.py` 回扫冲突。
- 段落全：译文段号与原文段一一对应（不漏、不重、不错位）；跨页/跨栏断段先归并再翻译。
- 关系准：数字+单位、`[n]` 引用、公式编号、图/表编号逐项守恒；否定/限定/因果/让步关系
  进人工核对清单。
- 可核验：每段译文带页码+段号定位与译法依据；译不准处显式标注，不静默改写。

## 2. 运行时路径与第一步（读合同）

- 材料与任务：`/input/case.json`（含 `case_id`、`output_contract`）、`/input/task.md`、
  材料文件（PDF/文本）按二者实际路径读取。
- 工作目录：`/app/work`（中间产物：`source_pages.json`、`source_full.txt`、
  `glossary.json`、`segments.json`、各核验报告）。
- 最终交付：`/app/output/result.json`（平台只认这里）。
- Skill 目录：`/skills/weekly-skill`（脚本必须用此绝对路径调用）。

**第一步永远**：读 `/input/case.json` 与 `/input/task.md` 的实际内容，取 `case_id`、
材料路径、`output_contract` 键名与结构；不凭标签猜内容，不按错误领域标签补造数据。

## 3. 预算纪律（每案例硬预算：64 次模型请求 / 900 秒 / 单响应 16384 token 含推理）

**两条铁律**：
1. 确定性工作全部交给 `scripts/` 下的脚本，**不消耗模型请求**；模型只做三件脚本做不了
   的事：**定译名、逐段翻译、写依据**。
2. 中途必须留下合法产物：预算过半（约第 32 次请求或 450 秒）时，先写一份
   `status: "partial"` 的完整 `result.json`，此后每次改进覆盖它。

**分阶段预算（单案例）**：

| 阶段 | 动作 | 模型请求 | 产出 |
|---|---|---|---|
| P0 读合同 | 读 case.json+task.md，确认材料路径与 output_contract | 1 | 计划 |
| P1 抽取 | pdftotext/pdf-text-tool 带坐标提取，控制字符正则剥离并报告数量 | 0–2 | 纯文本+页码 |
| P2 分段 | 按语义边界切段，写 segments.json 骨架（source 填、translation 留空） | 1 | 段号表 |
| P3 术语 | 抽候选→一次性定译名→glossary.json→结构校验 | 1–2 | 术语表 |
| P4 翻译 | 每批 2–4 段，携带上下文+锁定术语；批后跑核验 | 8–16 | 逐段译文 |
| P5 修复 | 三重核验问题逐条修译文或如实声明 | 0–4 | 核验报告 |
| P6 回填 | 镜像 output_contract 写 result.json，跑 verify_contract.py | 1–2 | 终稿 |

**禁止**：同一页反复提取；每段单独发一次请求；无术语表直接整篇翻译；核验未跑完宣称完成。
**预算不足时的降级顺序**：正文段落 → 摘要/结论 → 图注/表头 → 公式 → 参考文献逐条翻译；
舍弃项写入 `degradations` 与 `missing_information`，不得静默省略。

## 4. 执行流程（七步）

### 4.1 读合同（P0）
读 case.json 与 task.md；记录 `case_id`、材料路径、`output_contract` 键名；把材料文件
拷到 `/app/work/` 下工作。

### 4.2 抽取文本（P1，PDF 必须按 PDF 处理）
1. 若材料是 PDF：先 `pdfinfo`（可用时）看页数/加密，再 `pdftotext -bbox-layout`
   （poppler，输出坐标是 top-origin）或平台工具 `pdf-text-tool withPosition`。
   工具探测：`sh -c "command -v pdftotext"`；**都不可用时如实降级**：纯文本提取，
   坐标缺失写入 `degradations`。
2. 提取文本统一用正则剥离控制字符（不是 XML 解析）：`[\x00-\x08\x0b\x0c\x0e-\x1f]`
   替换为单个空格，替换次数写入 `change_log`；页眉/页脚/页码标记 `header/footer`，
   不并入正文。
3. 阅读顺序：双栏按列 x 桶分组、列内按 top-origin y 升序；顺序存疑处写入 `change_log`。
4. **无文字层/扫描件**：先 OCR（可用时）；不可用或失败 → `parse_status: "partial"`，
   `missing_information` 声明「文字层缺失，仅翻译可识别部分」，禁止凭空补正文。
5. 逐页存 `/app/work/source_pages.json`，并拼 `/app/work/source_full.txt`
   （供 4.5 回查原文）。

### 4.3 语义分段（P2）
- 按语义边界（段/节/图注块）切段；seg_id 用**一个一致前缀** `S1..Sn`；每段带 `page`
  （整数或跨页段 `"3-4"`）；**禁止跨页/跨栏在句中硬切**——先归并断段再翻译。
- 断段线索（供模型判定，判定写入 `change_log`）：段末无句末标点、下一段小写/数字开头、
  页末连字符。
- 写 `/app/work/segments.json` 骨架：`[{"seg_id","page","source","translation":""}]`，
  source 必须逐字来自原文（4.5 会被机器回查）。

### 4.4 术语表锁定（P3，术语表必须被真正执行）
1. 从 source 抽候选：缩写、大写开头多词短语、标题/摘要/关键词首现领域名词、频次≥2
   名词短语。模型一次性定译名：领域通用译名优先；全称与缩写各自成条；**一个源术语只允许
   一个锁定译名**；单复数/连字符变体视同同源，译名必须一致。
2. 写 `/app/work/glossary.json`：`[{"term","translation","first_page"}]`，
   `first_page` 为首现页码。
3. 结构校验（退出码 2 = 表有问题，**必须修到 0 才开始翻译**）：
```
python /skills/weekly-skill/scripts/term_consistency.py --glossary /app/work/glossary.json -o /app/work/glossary_check.json
```
4. 每个批次提示携带本批相关术语条目（原文+锁定译名），译文只允许照抄锁定译名；
   只写「注意术语一致」而无表+校验 = 违规。

### 4.5 分段翻译（P4）
- 每批 2–4 段（约 800–1600 字符）按段/节边界切批；批提示固定含：段号+页码+原文、
  本批相关术语条目、前一批末段译文（上下文）、严格输出格式。
- 规则：保留句边界；数字、单位、`[n]`、公式编号、图/表编号**原样保留**；否定与限定关系
  不得改写；每段输出 `{"seg_id","translation","confidence","basis"}` 追加进
  `/app/work/segments.json`。
- 译不准处显式标注：句内写 `[低置信：原因]` 或 `[未译：原因]`，同时进 `low_confidence_items`。
- 每 2 批跑一次术语回扫（提前发现漂移，避免返工）：
```
python /skills/weekly-skill/scripts/term_consistency.py --glossary /app/work/glossary.json --segments /app/work/segments.json -o /app/work/term_report_partial.json
```
出现 `locked_translation_missing`：在下一批提示中显式提醒，或回修已译批次。

### 4.6 三重机械核验（P5，交付前必经，报告留档）
```
python /skills/weekly-skill/scripts/conservation_check.py --segments /app/work/segments.json -o /app/work/conservation_report.json
python /skills/weekly-skill/scripts/align_check.py --segments /app/work/segments.json --source /app/work/source_full.txt -o /app/work/align_report.json
python /skills/weekly-skill/scripts/term_consistency.py --glossary /app/work/glossary.json --segments /app/work/segments.json -o /app/work/term_report.json
```
- 退出码：0=通过；1=路径/文件错误；2=硬违规（**先修译文再重跑直至 0**）。
- conservation 的 `missing`（数字/单位/引用/公式/图表编号缺失）逐条修；`likely_changed`
  与 `logical_markers`（否定/限定词计数）是人工核对清单，逐段复核后写入
  `low_confidence_items`。纯括号数字按公式编号硬校验；明显是枚举而非公式时用
  `--no-bare-paren` 降为提示并在 `change_log` 说明理由。
- align 的异常（seg_id 缺/重/乱、page 回退、空译、source 对不上原文）先修分段再修译文。
- 确实无法修复的（原文残缺、公式为图片、参考文献不可解析）：逐条写进
  `missing_information`，保留核验报告，`status` 如实写 `partial`。

### 4.7 回填 result.json 并终检（P6）
1. 逐键镜像 `case.json` 的 `output_contract`（键名/层级/类型照抄；缺值写 `null` 或
   `[]`，不删键、不改名）；翻译主结果放 `answer` 内，同时提供双语对照数组 `translation`
   （每段 `{"seg_id","page","source","translation","confidence","basis"}`）与
   `glossary`、`evidence`（页码/段号/图表定位）、`low_confidence_items`、
   `missing_information`、`change_log`、`degradations`。
2. `/app/output/result.json` 固定含：
   - `case_id`（= case.json 的 case_id）；
   - `status`（**答题状态**：`complete|partial|failed`）与 `parse_status`（**解析状态**：
     `complete|partial|failed`）分开如实写，扫描件/缺文字层时两者可以不同；
   - `missing_information`：未报告/缺失/冲突项声明（列表，或键→原因映射）。
3. 交付前终检（必跑）：
```
python /skills/weekly-skill/scripts/verify_contract.py --case /input/case.json --result /app/output/result.json
```
退出码 0 才算可交付；1 是路径/文件错误，2 是契约违规（缺键/空键/case_id 不匹配）——
按报告逐条修复后重跑，禁止绕过校验提交。

## 5. 输入输出约定

- `glossary.json`：`[{"term","translation","first_page"}]`；`first_page` 整数或数字字符串。
- `segments.json`：`[{"seg_id","source","translation","page"}]`；`page` 整数 ≥1 或
  `"a-b"` 跨页段；`seg_id` 前缀一致且连续（`S1..Sn`）。
- 双语对照：段落级对齐（seg_id+原文+译文），保留句边界；每段带页码定位，可回看原文。
- 未译标注规则：不确定/无法翻译的句子在 `translation` 中写 `[低置信：原因]` /
  `[未译：原因]` 并进 `low_confidence_items`，绝不静默跳过整段。

## 6. 异常处理

| 异常 | 处置 |
|---|---|
| PDF 无文字层 | OCR；不可用 → `parse_status: "partial"` + `missing_information` 声明，只译可识别部分 |
| 公式/表格为图片 | 原文图号 + `[图内公式，未译]` 占位，列入 `low_confidence_items` |
| 参考文献无法解析 | 只译可读部分，其余列 `missing_information`，不编造条目 |
| 原文残缺/语言混杂 | `degradations` 声明；逐句处理并标注 |
| pdftotext 等工具缺失 | 按 4.2 探测结果降级为纯文本提取并记录；不假装工具存在 |
| 核验脚本退出 2 | 修译文/分段后重跑；无法修复的逐条声明，绝不删报告 |
| verify_contract 退出 2 | 按报告修键名/补值/改 case_id 后重跑 |
| 预算将尽 | 立即写 `status: "partial"` 的 result.json（含已完成段），按降级顺序舍弃 |

## 7. 本地自检（提交前必跑，四个退出码全为 0）

```
python scripts/verify_contract.py --self-test
python scripts/term_consistency.py --self-test
python scripts/conservation_check.py --self-test
python scripts/align_check.py --self-test
```

每个脚本 `--help` 输出即全部 CLI 接口；SKILL.md 中每条命令与 `--flag` 必须与 `--help`
逐字一致，不得使用未声明的旗标。
