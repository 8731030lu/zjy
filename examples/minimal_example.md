# 最小调用示例（minimal example）

> **合成示例，非正式评测答案。** 本文、术语表与译文全部为自创示意材料，
> 仅用于说明本 Skill 的输入格式、调用方式与核验脚本的示意输出；
> 不冒充任何正式案例结果。

## 输入 1：合成英文学术短文（节选，带术语、数字单位、引用）

```
Synthetic excerpt. Perovskite solar cells have achieved a power conversion
efficiency of 25.7% with an open-circuit voltage of 1.12 V. The hole
transport layer was doped at 5 mg/mL, and the film absorbed up to 700 nm.
Prior work [12] and [12, 15] reported Eq. (2); see Fig. 4 and Table 1.
```

## 输入 2：glossary.json（模型一次性定译名，全篇锁定）

```json
[
  {"term": "perovskite solar cell", "translation": "钙钛矿太阳能电池", "first_page": 1},
  {"term": "power conversion efficiency", "translation": "光电转换效率", "first_page": 1},
  {"term": "open-circuit voltage", "translation": "开路电压", "first_page": 1},
  {"term": "hole transport layer", "translation": "空穴传输层", "first_page": 2}
]
```

## 输入 3：segments.json（分段翻译产物，双语对照 + 定位）

```json
[
  {"seg_id": "S1", "page": 1,
   "source": "Synthetic excerpt. Perovskite solar cells have achieved a power conversion efficiency of 25.7% with an open-circuit voltage of 1.12 V.",
   "translation": "合成节选。钙钛矿太阳能电池已实现 25.7% 的光电转换效率，开路电压为 1.12 V。",
   "confidence": "high", "basis": "术语照抄锁定译名；数字单位原样保留"},
  {"seg_id": "S2", "page": 1,
   "source": "The hole transport layer was doped at 5 mg/mL, and the film absorbed up to 700 nm.",
   "translation": "空穴传输层以 5 mg/mL 掺杂，薄膜可吸收至 700 nm。",
   "confidence": "high", "basis": "术语照抄锁定译名"},
  {"seg_id": "S3", "page": 1,
   "source": "Prior work [12] and [12, 15] reported Eq. (2); see Fig. 4 and Table 1.",
   "translation": "此前工作 [12] 与 [12, 15] 报道了式 (2)；见图 4 和表 1。",
   "confidence": "high", "basis": "引用/公式/图表编号原样保留"}
]
```

## 调用方式与示意输出（示意，非真实运行记录）

```
python scripts/term_consistency.py --glossary glossary.json --segments segments.json -o term_report.json
# 示意：exit 0；{"ok": true, "summary": {"n_conflicts": 0}}

python scripts/conservation_check.py --segments segments.json -o conservation_report.json
# 示意：exit 0；{"ok": true, "summary": {"n_missing": 0}}

python scripts/align_check.py --segments segments.json --source source_full.txt -o align_report.json
# 示意：exit 0；{"ok": true, "summary": {"n_anomalies": 0}}
```

若某段译文把「钙钛矿太阳能电池」写成「钙钛矿太阳电池」，
`term_consistency.py` 会输出 `locked_translation_missing` 冲突并以退出码 2 拒绝通过；
若译文把 `25.7%` 写成 `25.6%`，`conservation_check.py` 会将其列入 `missing` 并给出
`likely_changed`（同单位不同数值）提示；若段号漏 S3 或页码回退，
`align_check.py` 会输出对应异常并以退出码 2 拒绝通过——这些都是示意说明，
真实运行结果以脚本在真实材料上的输出为准。
