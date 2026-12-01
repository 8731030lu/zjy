# paper-translate-audited（阅读03｜文献翻译 · 红方候选 Skill）

深度工具 + 严格校验路线的文献翻译 Skill：模型只做「定译名、逐段翻译、写依据」，
术语一致性、数字/单位/公式/图表/引用守恒、段落对齐全部由三个零依赖确定性脚本承担，
交付前由共享契约验收器闸门检查。对应赛题四个硬指标：术语稳、段落全、关系准、可核验。

## 包内容（7 个 UTF-8 文本文件）

| 文件 | 用途 |
|---|---|
| `SKILL.md` | Skill 本体：触发条件、七步流程、预算纪律、异常处理、交付前终检 |
| `scripts/verify_contract.py` | 共享契约验收器，逐字复制自 `buct_p1/shared/verify_contract.py`（SHA-256 `460953A6…2BE75`，未改动） |
| `scripts/term_consistency.py` | 术语表一致性核验：同源术语多译名、锁定译名逐段回扫（漂移即冲突，退出码 2） |
| `scripts/conservation_check.py` | 守恒核验：数字+单位、`[n]` 引用、公式编号（含纯括号候选）、图/表编号逐项比对，输出缺失/改动清单 |
| `scripts/align_check.py` | 段落对齐核验：seg_id 连续、与原文一一对应、页码单调、可回查原文逐字比对 |
| `README.md` | 本文件 |
| `examples/minimal_example.md` | 最小调用示例（**合成示例**，非正式评测答案） |

## 依赖与运行时路径

- 零第三方依赖：三个功能脚本只使用 Python 3.8+ 标准库（`argparse/json/re/sys/...`）。
- 可选系统工具（运行时探测，缺了如实降级）：`pdftotext`（poppler，`-bbox-layout`）、
  `pdfinfo`、平台声明的 `pdf-text-tool` / OCR 工具。
- 评测时路径：Skill 安装于 `/skills/weekly-skill`；输入 `/input/case.json`、`/input/task.md`；
  工作目录 `/app/work`；交付 `/app/output/result.json`。

## 调用步骤（Agent 视角）

1. 读 `/input/case.json` 与 `/input/task.md`：取 `case_id`、材料路径、`output_contract`。
2. 抽取文本（PDF 走 `pdftotext -bbox-layout`，控制字符正则剥离并报告数量）；
   按语义边界分段写 `/app/work/segments.json`（`[{"seg_id","page","source","translation":""}]`）。
3. 抽术语→一次性定译名→写 `/app/work/glossary.json`（`[{"term","translation","first_page"}]`），
   结构校验：
```
python /skills/weekly-skill/scripts/term_consistency.py --glossary /app/work/glossary.json -o /app/work/glossary_check.json
```
4. 按批（每批 2–4 段）翻译，携带锁定术语与上文，译文回填 segments.json；批后跑术语回扫。
5. 三重核验（三条命令，退出码 2 的违规先修译文再重跑）：
```
python /skills/weekly-skill/scripts/conservation_check.py --segments /app/work/segments.json -o /app/work/conservation_report.json
python /skills/weekly-skill/scripts/align_check.py --segments /app/work/segments.json --source /app/work/source_full.txt -o /app/work/align_report.json
python /skills/weekly-skill/scripts/term_consistency.py --glossary /app/work/glossary.json --segments /app/work/segments.json -o /app/work/term_report.json
```
6. 回填 `/app/output/result.json`（`case_id`、镜像 `output_contract` 全部键、`status` 与
   `parse_status` 分开、`missing_information`），终检：
```
python /skills/weekly-skill/scripts/verify_contract.py --case /input/case.json --result /app/output/result.json
```

## 自检命令（本地）

```
python scripts/verify_contract.py --self-test
python scripts/term_consistency.py --self-test
python scripts/conservation_check.py --self-test
python scripts/align_check.py --self-test
```

四个命令退出码都应为 0（自测内含正反用例；退出码约定 0=通过、1=用法/IO 错误、2=违规）。
各脚本 `--help` 输出即全部 CLI 接口；SKILL.md 中的命令与旗标与之逐字一致。

## 数据格式

- `glossary.json`：`[{"term","translation","first_page"}]`；`first_page` 为首现页码。
- `segments.json`：`[{"seg_id","source","translation","page"}]`；`page` 整数 ≥1 或跨页段
  `"a-b"`；`seg_id` 用一致前缀连续编号（如 `S1..Sn`）。
- 双语对照：段落级（seg_id+原文+译文），保留句边界，每段带页码定位；
  译不准处句内写 `[低置信：原因]` / `[未译：原因]` 并进 `low_confidence_items`。

## 适用边界与已知限制（如实声明）

1. `conservation_check.py` 不识别无括号上标式引用（如裸 `12,14`）与纯数字编号格式
   （如 `[1]-[3]` 展开式）；此类项由模型补进人工核对清单。
2. 纯括号数字按公式编号候选做硬校验；纯枚举场景用 `--no-bare-paren` 降为提示。
3. 术语匹配允许锁定单数术语命中复数出现（末尾 `s` 容差）；不规则复数需单独成条。
4. 术语审计按「锁定译名必须出现在含该术语的段译文中」判定漂移，不能识别语义等价但
   文字不同的译法——因此规则是译文必须照抄锁定译名。
5. 无文字层 PDF 依赖 OCR；不可用时输出 `parse_status: partial`，绝不补造正文。
6. 示例与自测案例全部为合成材料，不冒充正式案例结果；正式成绩由平台固定案例评定。

## 维护信息

- 版本 1.0.0；适用任务：科研论文/技术报告文本翻译（含图注、表头、公式与引用标记）。
- 复用方法：换新材料只需重跑 SKILL.md 第 4 节流程；术语表可跨篇积累。
- 正式提交前请在提交目录根放置 `GITHUB_URL.txt`（第一行 GitHub 公开链接）；
  本候选包为保持 7 文件结构未包含该文件。
