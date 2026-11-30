---
name: literature-translation
description: 将科研论文翻译为可核验的双语对照结果，锁定术语表并全篇回填、段落级对齐、保护数字单位公式与文献编号、逐段指回原文证据。用于文献翻译、双语对照、术语一致性翻译、长文分段续译与译文核验。
---

# 文献翻译 Skill

把一篇（或指定段落区间的）真实科研论文翻译为**可复核的双语对照结果**。验收四口径：**术语稳、段落全、关系准、可核验**。

## 输入与输出

读 `/input/case.json`（`case_id`、任务、材料路径、`output_contract`）与 `/input/task.md`（目标语言、范围、格式）。**逐条读 `output_contract`，抠出确切字段名，不得改名、漏项、错填**。材料读实际文件，不凭标签猜内容。工作目录 `/app/work/`，产物 `/app/output/`。

### result.json（状态分离 + 可核验）

```json
{
  "case_id": "…",
  "parse": { "status": "ok | partial | failed", "reason": "…" },
  "case_status": "complete | incomplete | blocked | failed",
  "status_reason": "…",
  "main_result": { "translation": "…", "bilingual": "…", "terminology": "…" },
  "document_structure": {
    "title": { "text": "…", "page": 1 },
    "author": { "text": "…", "page": 1 },
    "abstract": { "page": 1 },
    "sections": [ { "heading": "…", "page": 2 } ],
    "figures": [ { "caption": "…", "page": 3 } ],
    "tables": [ { "header": "…", "page": 4, "rows": 5 } ],
    "formulas": [ { "number": "(1)", "page": 2 } ],
    "references": [ { "number": 1, "page": 10 } ]
  },
  "evidence": [ { "para_id": "P1", "page": 1, "quote": "…原文逐字…" } ],
  "uncertainty": { "unreported": [], "ambiguous": [], "untranslated": [] },
  "verification": {
    "required_fields": "pass | fail", "contract_coverage": "pass | fail",
    "page_range": "pass | fail", "verbatim_quote": "pass | fail",
    "number_traceability": "pass | fail", "table_rowcol": "pass | fail",
    "missing_declaration": "pass | fail"
  },
  "change_log": ["…"]
}
```

**状态由校验决定，不由乐观决定**：
- `parse.status` 只反映文档能否读（读全 = ok；有残缺 = partial；读不了 = failed）；
- `case_status` 反映 `output_contract` 必填字段是否答完（全答完且过校验 = complete；缺项 = incomplete；答不出已声明 = blocked；运行失败 = failed）；
- 生成结果时先写 `incomplete`，答不出的字段写 `"missing_information（对象不存在/原文未报告/解析失败）"` 并记 `blocked`，只有全部必填字段通过证据校验才允许改 `complete`；
- 合同字段在 `main_result` 里，并把合同根字段**镜像**到 result 根（如 `result["answer"]`），评委按顶层取值也能拿到。

## Workflow

### 1. 读输入，划边界
读 `case.json` 与 `task.md`，逐条列出 `output_contract` 的必填字段清单；确定目标语言、范围、输出字段。记录 `case_id` 与材料路径。区间任务先定位起止页/段。

### 2. 抽取原文、编号并建 document_structure
读材料实际文件，抽取全文文本，写 `/app/work/source.json`。给每个语义段 `para_id`（P1、P2…），跨页/跨栏/跨章节续段合并，`kind` 区分 `body/heading/caption/table/formula/reference`。**同时**抽取标题、作者、摘要、章节标题、图题注、表（表头/行数/跨页）、公式编号、参考文献，逐项带页码，写入 `document_structure`。小段（图注/表头/公式/文献）不可跳过。

### 3. 建术语表并锁定
从标题/摘要/正文/图注/结论抽术语与缩写，定唯一译名，写 `/app/output/terminology.tsv`。**先锁定、后使用、遇新回填**：翻译只准用表内译名。

### 4. 逐段翻译（硬约束）
逐段翻译，携带"上一段要点 + 活动术语表"。每段必须遵守：
- **数字与单位**：数值、量纲、误差、区间符号（±、~、≤、≥、×、^）原样；不换算、不四舍五入；正负号、数量级（10³/10⁻³）、小数位、数字与单位绑定不丢不改。
- **公式**：公式内容与编号保留，只译包围文字。
- **编号**：文献 `[1]`、图 `Fig. 3`、表 `Table 2`、公式 `Eq. (4)` 原样。
- **否定与限定**：not / only / unless / at least / at most / no / without / approximately / up to 精确译出，不丢、不反、不弱化（极性不反转、强度不升降）。
- **指代**：this / it / they / former / latter 指代不明时译成显式名词。
- **因果与让步**：because / due to / although / despite / whereas / however 关系保留。
- **术语**：一律用锁定译名；缩写首现给全称。

### 5. 双语对照输出
每段一行写 `/app/output/bilingual.md`：`para_id | 原文 | 译文 | 页码 | 章节 | 类型 | 备注`。译不准/存疑处标 `【未译】/【待确认】/【OCR 存疑】`。

### 6. 写结果（parse.status + case_status）
写 `/app/output/result.json`：`parse.status` 按文档可读性；`case_status` 按必填字段完成度（先 `incomplete`，过校验后 `complete`）；`evidence` 给**每个关键结论**一条 `{para_id, page, quote}`（quote 为原文逐字引用）；`document_structure` 逐项带页码。

## Validation（7 项，逐项 pass/fail）

写结果前逐项执行，每项在 `verification` 写 `pass`/`fail`：
1. **required_fields**：`output_contract` 每个必填字段都有值，空字段 = fail。
2. **contract_coverage**：合同字段全部出现在 `main_result` 且字段名一致。
3. **page_range**：所有 `page` 都在文档实际页码范围，无越界。
4. **verbatim_quote**：每条 `evidence.quote` 能在原文**逐字命中**；命不中 = fail。
5. **number_traceability**：译文里每个数字都能在对应原文 `quote` 里找到，无凭空数字。
6. **table_rowcol**：表格的 表头/行数/列值 与原文一致。
7. **missing_declaration**：答不出的字段都写了 `missing_information` 且 `case_status=blocked`，无静默空值。

发现 `fail` → **就地修正 → 重验该项**；修正后仍无法判定的列入 `uncertainty`，不写成事实。

## Failure modes

| 症状 | 动作 |
|---|---|
| 文字层缺失/扫描件 | OCR 识别，识别不清标 `【OCR 存疑】` 并保留原文 |
| 公式/表格为图片 | 保留原样，标"图内未译"；不凭视觉猜数字或公式 |
| 参考文献无法解析 | 原样保留，不猜测补全 |
| 原文残缺/截断 | `case_status=blocked`，写清缺失范围 |
| 必填字段答不出 | 写 `missing_information` + 原因，记 `blocked` |
| 材料缺失 | `parse.status=failed`，`case_status=failed`，写原因 |

不编造原文没有的数据或内容。

## 预算

64 次请求 / 900 秒 / 单响应 ≤16384 token。**先求全文覆盖，再求局部精致**：读入→抽取→术语→翻译→对照→校验→输出，每阶段一次或几次请求；每完成一阶段即写盘，失败仍有部分产物。降级顺序：① 全文段落覆盖 → ② 术语一致 → ③ 数字/公式/引用保护 → ④ 逐条证据。

## 资源

`resources/terminology_schema.md`（术语表格式）、`resources/bilingual_schema.md`（段号/对齐/evidence 格式）、`resources/verification_checklist.md`（四查清单）、`resources/error_handling.md`（异常处理）、`resources/usage.md`（使用说明与示例）。
