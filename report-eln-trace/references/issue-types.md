# 问题类型定义

> 启用 9 类问题类型。`REPORT_INFO_NOT_SUPPORTED_BY_ELN` 已废弃。SAMPLE_TRACE_UNCERTAIN 暂不启用。

## 问题类型总览

| # | 类型 | 含义 | 算错误? | 需人工? | Severity |
|---|------|------|:------:|:------:|:--------:|
| 1 | `VALUE_MISMATCH` | 明确对应的报告值与来源值不一致 | 是 | 是 | CRITICAL / HIGH |
| 2 | `SOURCE_MISSING` | 客观信息在所有可用数据源中找不到来源 | 否 | 是 | HIGH |
| 3 | `SOURCE_UNCERTAIN` | 多个候选来源，无法确定 | 否 | 是 | HIGH |
| 4 | `FORMULA_UNVERIFIED` | 公式/派生值无法验证 | 否 | 是 | HIGH |
| 5 | `UNIT_NORMALIZATION_NOTICE` | 单位不同但可换算等价 | 否 | 否 | LOW |
| 6 | `FIELD_MAPPING_UNCERTAIN` | 字段语义映射不确定 | 否 | 是 | HIGH |
| 7 | `REPORT_INFO_NOT_SUPPORTED_BY_ELN` | ⛔ **已废弃**。来源在附件中找到且一致时 issue_type 为 null，不展示到差异报告 | — | — | — |
| 8 | `STANDARDIZATION_SUGGESTION` | 命名/单位/缩写不统一建议 | 否 | 否 | LOW |
| 9 | `NEED_HUMAN_REVIEW` | 其他无法自动判断 | 否 | 是 | HIGH |
| 10 | `PARSING_INSUFFICIENT` | 附件存在但因编码/格式限制无法自动提取 | 否 | 是 | HIGH |

---

## 详细定义

### 1. VALUE_MISMATCH

**定义**: 报告字段与来源字段能够明确对应，但数值/文本不一致。

**触发条件**:
- 字段语义已确认
- 来源唯一且明确
- 标准化后值不同

**输出要求**:
```yaml
issue_type: "VALUE_MISMATCH"
severity: "CRITICAL" | "HIGH"
confidence: "High" | "Medium"
```

**NOT**: 单位表达不同但等价 → 应输出 UNIT_NORMALIZATION_NOTICE。

---

### 2. SOURCE_MISSING

**定义**: 报告中的数值、检测结果、公式结果等核心数据在所有可用数据源（ELN 正文 + 外部附件）中找不到明确来源。

**触发条件**:
- 该信息属于数值/检测结果类别
- 在所有候选 ELN component 及关联附件中搜索后无匹配

**NOT**: 这不是判"报告错误"，而是"未在当前可用数据源中找到来源"。

---

### 3. SOURCE_UNCERTAIN

**定义**: 存在多个 ELN 候选来源，**或候选来源存在但来源归因证据不足**，Agent 无法确定报告采用哪一个。

**触发条件**:
- ELN 中 ≥2 个位置都可能是报告的来源
- **候选来源存在但 source_attribution 评分不足**（如值相同但 field_semantic_match=weak, object_match=weak）
- CANDIDATE_ONLY 的 candidate 无法升级为 ACCEPT_AS_SOURCE
- 无法通过样品编号、字段名、上下文区分

**NOT**: 不能在证据不足时只输出一个来源当 traced。

**输出要求**:
```yaml
candidate_evidence:
  - serial_no: ""
    section_title: ""
    field_name: ""
    raw_value: ""
    source_path: ""
    reason: "为什么它可能是来源"
    source_attribution:
      total_score: 0
      attribution_decision: "CANDIDATE_ONLY"
```

**禁止**: 不得在证据不足时擅自选择唯一来源。

---

### 4. FORMULA_UNVERIFIED

**定义**: 报告值疑似由公式、汇总、派生计算得出，但公式、数据范围或来源字段无法确认。

**触发条件**:
- 报告值在 ELN 中找不到直接对应值
- 但报告值疑似由 ELN 中多个值计算得出
- 公式未在报告/ELN/规则库中明确给出

**禁止**: Agent 不得用通用知识自行推导公式。

---

### 5. UNIT_NORMALIZATION_NOTICE

**定义**: 报告与 ELN 使用不同单位但换算后数值等价。

**触发条件**:
- 例如: 0.1M vs 100mM, 1000mL vs 1L

**输出**: 不作为错误，仅提示。建议后续统一单位表达。

---

### 6. FIELD_MAPPING_UNCERTAIN

**定义**: 报告字段与 ELN 字段看起来相关，但无法确认是否同义。

**触发条件**:
- 字段名相似但不完全相同
- 上下文不足以确认映射关系

---

### 7. REPORT_INFO_NOT_SUPPORTED_BY_ELN（⛔ 已废弃）

**此类型已废弃，不再产出。**

**废弃原因**：来源追溯成功（`SOURCE_FOUND`）的字段不应产生 issue_type。报告值与来源值一致即为"确认无误"，无论来源是 ELN 正文还是外部附件。审核人员不关心数据在哪个文件里——他们关心的是"有没有原始证据、证据是否一致"。`数据来源` 列已经记录了出处。

**旧 findings 转换规则**：

| 旧 verdict | 旧 issue_type | → | 新 verdict | 新 issue_type | 动作 |
|-----------|---------------|---|-----------|------------|------|
| `SOURCE_FOUND` | `REPORT_INFO_NOT_SUPPORTED_BY_ELN` | → | `SOURCE_FOUND` | `null` | 过滤掉（来源已找到，值一致） |
| `SOURCE_MISSING` | `REPORT_INFO_NOT_SUPPORTED_BY_ELN` | → | `SOURCE_MISSING` | `SOURCE_MISSING` | 保留展示（真的找不到） |

---

### 8. STANDARDIZATION_SUGGESTION

**定义**: 发现单位、缩写、缓冲液名称、字段命名等不统一，建议后续规范化。

**触发条件**:
- 同一概念在报告和 ELN 中使用不同表达
- 含义相同但写法不同

**NOT**: 不判为错误，仅作为规范化建议。

---

### 9. NEED_HUMAN_REVIEW

**定义**: 其他无法自动判断的问题，需人工确认。

**触发条件**:
- 疑似涉及跨章节来源链路（如样本来源追溯）
- 其他 8 类无法覆盖的不确定情况

**输出要求**: `human_review.question` 必须包含明确问题，不得泛泛写"需人工确认"。

---

### 10. PARSING_INSUFFICIENT

**定义**: 数据存在于附件中，但因 PDF 中文 CMap 字体乱码等格式限制，自动提取能力不足。

**触发条件**:
- 附件已成功下载
- 文本提取受阻（如 WPS PDF 的 Identity-H CMap 导致中文乱码）
- 且视觉兜底（多模态 LLM 阅读渲染页面）后仍无法确认目标值

**与 SOURCE_MISSING 的区别**:
- SOURCE_MISSING: 数据不在候选来源中，或附件不可及
- PARSING_INSUFFICIENT: 确认数据存在于附件中（有数值锚定），但中文语义无法自动提取

**输出要求**:
- `issue_type: "PARSING_INSUFFICIENT"`，`severity: "HIGH"`
- `detail` 必须写明附件文件名、页码、具体障碍（如"第4页表格数值匹配但中文表头乱码，无法确认字段对应关系"）

---

## 暂不启用

### SAMPLE_TRACE_UNCERTAIN（暂不启用）

**原因**: 样品来源链路追溯需求未确认，暂不启用。

**替代处理**: 遇疑似跨章节来源问题时，使用 `NEED_HUMAN_REVIEW` 并备注:
