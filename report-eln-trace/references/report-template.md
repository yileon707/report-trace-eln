# 差异报告输出规范

> 本文档是 Step 3（输出差异报告）的必读文档，定义输出格式的唯一标准。
> SKILL.md 和 trace-principles.md 中涉及输出格式的描述，以本文档为准。
>
> **面向审核人员**：如需了解如何阅读和理解差异报告，请参阅 [`how-to-read-report.md`](how-to-read-report.md)。

---

## 一、输出产物

每次追溯审计输出两份文件：

| 产物 | 格式 | 用途 | Schema 定义 |
|------|------|------|:----------:|
| findings JSON | `.json` | 机器可读，供后续分析/归档 | 本文档 §三 |
| 差异报告 | `.md` | 人可读，供审核人员查看 | 本文档 §二 |

---

## 二、Markdown 差异报告格式

### 2.1 报告头部

```markdown
# {项目编号} {审计范围} 报告-ELN 来源追溯与一致性校验报告

> **报告文件**: {报告文件路径}
> **审核日期**: {YYYY-MM-DD}
> **审核范围**: {如 第4章 全章节 (Tables 4-84)}
> **候选 ELN**: {ELN编号列表，如 NB25575-4, NB25575-7}
> **版本**: {版本号}
```

### 2.2 审核概况

```markdown
| 指标 | 数量 |
|------|------|
| 追溯字段总数 | {N} |
| SOURCE_FOUND | {N} |
| VALUE_MISMATCH | {N} |
| SOURCE_MISSING | {N} |
| SOURCE_UNCERTAIN | {N} |
| 其他（FORMULA_UNVERIFIED / NEED_HUMAN_REVIEW 等） | {N} |
```

统计项与 issue-types.md 的 9 类对应。如有某类无发现，可省略该行。

### 2.3 差异汇总表

差异以**逐节子表**形式呈现，每个报告子章节一个子表。

#### 表头（固定）

```
| # | 表格 | 字段 | 报告值 | 来源值 | 说明 | 数据来源 | 严重性 |
```

#### 列定义

| 列名 | 含义 | 合法值 / 格式 | JSON key |
|------|------|-------------|----------|
| `#` | 行序号 | 从 1 递增 | — |
| `表格` | 报告表格编号及标题 | `Txx：标题` 格式，如 `T22：AEX上样载量测试结果Results of AEX Loading Capacity`。标题取自 `all_tables.json` 的 `title` 字段。禁止仅写 `T22` 或 `T20/T25` | `table_number` + `table_title` |
| `字段` | 被追溯的字段 | 具体描述，如 `50mg/mL, HCD`，禁止 `全部` | `field_path` |
| `报告值` | 报告中该字段的值 | 实际值，禁止 `同上` | `report_value` |
| `来源值` | 数据来源中对应字段的值 | 实际值，可能来自 ELN JSON 正文或外部附件（PDF/DOCX/XLSX 等）。不存在则写 `不存在` | `source_value` |
| `说明` | 差异描述与判断依据 | 面向审核人员的解释文本。内容必须具体，禁止"同上"。审核人读完说明即可理解问题性质，无需参考内部标签。差异表中每一行都必须填写说明，不得留空 | `explanation` |
| `数据来源` | 值的来源位置 | ELN JSON 路径、外部附件引用（含页码/表号）、或 `"不存在"`。禁止 `同上模式` | `data_source` |
| `严重性` | 严重程度 | `CRITICAL` / `HIGH` / `MEDIUM` / `LOW`。纯确认无误（不展示到报告）的行严重性为 `INFO` | `severity` |

#### 原子性规则

1. **一行一字段**: 每行仅描述一张表的一个字段。T53 和 T54 的数据分属不同表，必须分两行。
2. **数值必须具体**: 报告值和来源值列必须写出实际数值，禁止填"全部"、"同上"、"同前"。
3. **数据来源必须具体**: 写出 JSON 路径或外部附件引用，禁止占位符。
4. **表格编号必须单一且带标题**: 写 `T22：AEX上样载量测试结果Results of AEX Loading Capacity` 而非 `T22` 或 `T20/T25`。标题取自 `all_tables.json` 中该表的 `title` 字段。
5. **每行自包含**: 即使相邻行相似，也必须独立写出全部字段值。

#### 展示过滤规则

**差异表只展示需要审核人员关注的行，不展示"确认无误"的字段。** 过滤标准：

| 是否展示 | 条件 | 原因 |
|:------:|------|------|
| ✅ 展示 | 说明列描述了数值不一致、来源缺失、来源不确定、命名/格式建议等问题 | 需审核人员关注 |
| ❌ 不展示 | 说明列为"来源追溯成功，值一致"类确认信息 | 确认无误，计入概况统计 SOURCE_FOUND 总数 |

> 内部按 verdict + issue_type 组合执行过滤（`SOURCE_FOUND + null` → 不展示），但 Markdown 报告不输出这两列。详见 SKILL.md Step 2.5。

纯确认无误的字段不需要人工复查。审核概况统计表已体现追溯覆盖率和匹配率。

#### 说明列（替代逐行说明段落）

差异说明已**内联到表格的 `说明` 列**中，不再在表格下方单独呈现逐行说明段落。审核人员在同一行内即可看到：字段 → 报告值 → 来源值 → **说明（关键分析）** → 数据来源 → 严重性。

`说明` 列的内容要求：

1. 差异表中每一行都必须填写说明，不得留空
2. 说明内容必须具体，禁止 "同上"、"类似"、"参阅上文" 等占位符
3. 面向审核人员，解释差异性质、判断依据、建议动作
4. 说明列需让审核人无需参考内部标签（verdict/issue_type）即可理解问题性质

#### 正文参数差异表

正文段落参数追溯结果以独立小节呈现（`## 正文参数追溯`），与表格差异汇总分开。

**表头（固定）**：

```
| # | 章节 | 参数类型 | 参数值 | 来源值 | 说明 | 数据来源 | 严重性 |
```

**列定义**：

| 列名 | 含义 | 说明 |
|------|------|------|
| `章节` | 参数所属的子章节 | 如 `§4.4.1 实验材料和设备` |
| `参数类型` | 参数类别 | `数值型参数` / `设备名称/型号` / `材料名称/规格` / `操作条件` / `样品/批号` / `缓冲液配方` |
| `参数值` | 报告中该参数的值 | 含原文上下文 |
| `来源值` | 数据来源中对应的值 | 可能来自 ELN JSON 正文或外部附件 |
| `说明` | 差异描述与判断依据 | 面向审核人员的解释文本，内容必须具体。与差异汇总表的说明列要求一致 |
| `数据来源` | ELN JSON 路径 | 标注到子章节级别（如 `NB25575-4 > comp[2] 层析柱 > ds[3], §4.4.1 正文段落`） |
| `严重性` | 严重程度 | `CRITICAL` / `HIGH` / `MEDIUM` / `LOW` |

#### 反例（禁止）

| 表格 | 字段 | 报告值 | 来源值 | 说明 | 数据来源 | 严重性 |
|------|------|--------|--------|------|---------|--------|
| T53-55 | 过滤器信息+工艺参数 | 全部 | 不在ELN正文中 | 同上 | 外部附件 | HIGH |
| T20/T25 | 设备厂商标准化 | 同上模式 | 同上 | (空) | 同上模式 | LOW |

#### 正例（正确）

| # | 表格 | 字段 | 报告值 | 来源值 | 说明 | 数据来源 | 严重性 |
|---|------|------|--------|--------|------|---------|--------|
| 1 | T53：实验材料 Experimental Materials | 除病毒预过滤器名称 | Viruclear PDT | Viruclear PDT | 附件中确认该值存在且一致，无需关注 | NB25575-18 > 附件 CBT-LS-TR251229-2333.docx, Table[3] | — |
| 2 | T58：实验材料 Experimental Materials | 膜包批号 | 5C06G77102 | 不存在 | 在ELN正文和TFF附件PDF中均未找到批号记录，需人工确认此批号来源 | NB25575-18 + 附件 CBT-LS-TR260104-2400.pdf（均未找到） | HIGH |
| 3 | T60：浓缩及换液测试结果 | 浓缩/Concentration, TMP | 0.30 bar | 0.35 bar | 报告写TMP=0.30 bar，TFF附件Table[7]换液步骤实测TMP为0.35 bar。报告将浓缩和洗滤TMP统一写为0.30，与原始数据不符 | NB25575-18 > 附件 CBT-LS-TR260104-2400.pdf, Table[7] | HIGH |
| 4 | T58：实验材料 | 洗滤缓冲液pH | pH6.0 | pH5.938 | 报告pH写6.0(约整)，ELN精确值为pH5.938，建议标注精确值 | NB25575-18 > comp[3] 缓冲液 > ds[2] | LOW |
| 5 | T56：除病毒过滤结果 | NF pool / SEC-HPLC HMWs% | 0.73 | 0.37 | 报告NF pool HMWs=0.73，ELN记录为0.37，差异显著，需核实哪个数据正确 | NB25575-18 > comp[8] 送检结果汇总表 Row[5] | CRITICAL |

**示例解读**：
- 行 1：附件中找到来源且值一致，严重性为 `—`（不适用）。**此行在 Step 2.5 过滤后不会出现在最终报告中**，此处仅作为 findings JSON 格式参考
- 行 2：在所有数据源（ELN + 附件）中均找不到，严重性 = HIGH，**展示在报告中**
- 行 3：附件中找到来源但值不一致（0.30 vs 0.35），严重性 = HIGH，说明列已充分解释差异
- 行 4：值匹配但表达不精确（约整 vs 精确值），严重性 = LOW
- 行 5：ELN 正文中找到来源但值不一致，严重性 = CRITICAL

---

## 三、JSON Schema

每条 finding 为一个 JSON 对象。所有字段必填（除非标注可选）。

```json
{
  "section": "4.6",
  "table_number": 22,
  "table_title": "Table 22 AEX层析载量测试结果",
  "field_path": "50mg/mL, HCD",
  "report_value": "210",
  "source_value": "<0.14",
  "data_source": "NB25575-12 > comp[8]实验结果/实验结论 > D1025-251106-Y01, HCD列",
  "verdict": "VALUE_MISMATCH",
  "issue_type": "VALUE_MISMATCH",
  "severity": "CRITICAL",
  "confidence": "High",
  "detail": "(可选) 差异描述、判断依据等附加说明",
  "explanation": "(可选) 面向审核人员的差异说明，对应 Markdown 表格的'说明'列",
  "filtered": false,
  "filter_reason": "(仅 filtered=true 时) 过滤原因，如 '空白字符标准化后一致: 3 CV vs 3CV'"
}
```

### 字段说明

| JSON key | 类型 | 说明 | 合法值 |
|----------|------|------|--------|
| `section` | string | 报告章节 | 如 `"4.6"` |
| `table_number` | int | 表格编号 | 如 `22` |
| `table_title` | string | 表格标题 | 如 `"Table 22 AEX层析载量测试结果"` |
| `field_path` | string | 被追溯的字段描述 | 如 `"50mg/mL, HCD"` |
| `report_value` | string | 报告中该字段的值 | — |
| `source_value` | string | 数据来源中对应字段的值 | 可能来自 ELN JSON 正文或外部附件。不存在则写 `"不存在"` |
| `data_source` | string | 数据来源路径或引用 | ELN JSON 路径，或 `"外部附件 {文件名}, {位置}"`（位置：PDF 页码/表号、DOCX 表/行、XLSX Sheet+单元格等，见 attachment-parsing-guide.md §七），或 `"不存在"` |
| `verdict` | string | 追溯结果类型 | `SOURCE_FOUND` / `VALUE_MISMATCH` / `SOURCE_MISSING` / `SOURCE_UNCERTAIN` |
| `issue_type` | string | 问题类型 | 见 issue-types.md 10 类（含 `PARSING_INSUFFICIENT`），SOURCE_FOUND 且无问题时可为 `null` |
| `severity` | string | 严重程度 | `CRITICAL` / `HIGH` / `MEDIUM` / `LOW` / `INFO`。`INFO` 仅用于内部标记（纯确认无误），INFO 行不展示到差异表中 |
| `confidence` | string | 置信度 | `High` / `Medium` / `Low` |
| `detail` | string | (可选) 附加说明 | 差异描述、判断依据、建议动作等 |
| `explanation` | string | (可选) 差异说明 | 面向审核人员的解释文本，对应 Markdown 报告中差异表的 `说明` 列。内容具体，禁止"同上" |
| `filtered` | bool | (可选) 是否被 Step 2.5 过滤 | `true` / `false`。被过滤的行不出现在 Markdown 报告中，但保留在 JSON 中 |
| `filter_reason` | string | (仅 filtered=true 时) 过滤原因 | 如 `"空白字符标准化后一致: '3 CV' vs '3CV'"` |

### 判定与问题类型的对应关系（完整决策矩阵 — 内部分类用）

> **此表定义内部分类逻辑。`verdict` 和 `issue_type` 在 Markdown 差异报告中不渲染为单独的列**——它们仅存在于 JSON findings 中，供内部过滤、统计和归档使用。Markdown 报告通过 `说明` 列和 `严重性` 列向审核人传达问题性质。

| verdict | issue_type | severity | 展示？ | 说明 |
|---------|-----------|:---:|:---:|------|
| `SOURCE_FOUND` | `null` | INFO | ❌ | 在任何数据源中找到，值一致。完全不展示 |
| `SOURCE_FOUND` | `STANDARDIZATION_SUGGESTION` | LOW | ✅ | 找到且一致，但命名/格式不统一 |
| `SOURCE_FOUND` | `UNIT_NORMALIZATION_NOTICE` | LOW | ✅ | 找到且一致，但单位表达不同 |
| `VALUE_MISMATCH` | `VALUE_MISMATCH` | HIGH / CRITICAL | ✅ | 找到来源但值不一致 |
| `SOURCE_MISSING` | `SOURCE_MISSING` | HIGH | ✅ | 所有数据源都找不到 |
| `SOURCE_MISSING` | `PARSING_INSUFFICIENT` | HIGH | ✅ | 附件存在但因编码/格式/结构限制无法提取 |
| `SOURCE_UNCERTAIN` | `SOURCE_UNCERTAIN` | HIGH / MEDIUM | ✅ | 多个候选来源，无法确定 |
| `SOURCE_UNCERTAIN` | `FIELD_MAPPING_UNCERTAIN` | HIGH | ✅ | 字段语义映射不确定 |
| — | `FORMULA_UNVERIFIED` | HIGH | ✅ | 公式/派生值无法验证 |
| `SOURCE_UNCERTAIN` | `NEED_HUMAN_REVIEW` | HIGH | ✅ | 其他无法自动判断（含未知/未覆盖格式） |

> **废弃**: `REPORT_INFO_NOT_SUPPORTED_BY_ELN` 不再使用。旧 findings 中的此类型按 issue-types.md §7 的转换规则处理。

### 字段值约束

`report_value`、`source_value`、`data_source`、`field_path`、`detail`、`explanation` 字段的值中**不得包含未转义的 `|` 字符**。

- `|` 在 Markdown 管道表中是列分隔符。若单元格值含裸 `|`，渲染器会将其解析为列边界，凭空多出列，导致后续所有列向右移位
- 如需表达"或"/"分隔"语义，使用 `/` 替代
- 如果原始数据中确实存在 `|`（如中文报告的中英文对照写法 `层析系统 | AKTA`），写入 JSON 前替换为 `/`（`层析系统 / AKTA`）
