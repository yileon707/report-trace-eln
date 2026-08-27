# 来源追溯方法指南

> 本文档指导 Agent 如何判断报告中的一个值是否能在 ELN 中找到可证明的来源。
> 是 Step 2（执行来源追溯）的必读文档。

---

## 一、核心原则

### 1. 证据优先

来源追溯的核心不是判断两个值是否看起来相同，而是判断报告中的每一项信息是否能够被 ELN 原始记录中的可信证据支持。

对每个报告值，必须回答三个问题：

- 报告中这个信息是什么？
- ELN 中支持它的证据在哪里？
- 两者是否在同一语义对象、同一字段含义、同一单位和同一比较规则下成立？

### 2. 先找来源，再比数值

追溯逻辑优先级：

1. 报告中出现了什么信息？
2. 该信息是否能在**任何可用数据源**（ELN JSON 正文 + 外部附件）中找到来源？
3. 如果找到来源，是否能做数值/单位/参数一致性校验？
4. 如果不能确定，输出人工复核项。

不得先比数值再补来源。

### 3. 值相同只是弱证据

即使报告值与 ELN 某个值完全相同，也不能仅凭数值相同就认定来源一致。必须结合字段名、检测项目、样品编号、表格标题、单位、上下文和 source_path 综合判断。

### 4. 不确定性必须显式暴露

以下情况应主动标记不确定或人工复核，不得隐藏：

- 一个报告信息对应多个 ELN 候选来源
- 字段语义相似但无法确认是否同义
- ELN 中多个位置出现相似字段但值不同
- 公式或派生规则不明确
- 原始 JSON 结构未被完整解析

### 5. 禁止在缺少证据时强行判定

当发现多个候选来源、字段语义不确定或公式不明确时，不得：擅自选择唯一来源、凭相似度选择候选、用通用知识替代 ELN 证据、在没有 source_path 的情况下标记 High confidence、仅凭 value_match 输出 SOURCE_FOUND。

### 6. source_path 强制

每条追溯结论必须绑定 `source_path`，格式为：
- ELN 正文：`{ELN编号} > component[{index}] > {标题} > {字段/行定位}`
- 外部附件：`{ELN编号} > 附件 {文件名}, {页码/表号}`

没有 source_path 的结论不得输出为 High confidence。

### 7. Raw value 与 Normalized value 分离

所有数值在标准化前必须先保留 raw value。标准化只能减少假差异（如 "0.1M" vs "100mM"），不能掩盖真实差异（如 "pH7.0" vs "pH7.2"）。

### 8. 人工复核问题结构化

无法确定时，提出的问题应结构化：我无法确定的问题是什么？当前有哪些候选解释？每种解释会导致什么结论？我需要人类确认哪一条？

### 9. 附件穿透追溯

当 ELN 正文结构化数据中找不到某字段的来源时，检查该表是否关联外部附件（通过 Step 1 产出的附件注册表）。

若有关联附件，按 `attachment-parsing-guide.md` 的策略执行：

1. 调用 `mcp__eln-mcp__download_attachment(file_url)` 下载至 `tmp/`（同一附件不重复下载）
2. .docx → `python-docx` 全文解析
3. .pdf → 三层降级：pdfplumber 文本 → 数值锚定 → 多模态视觉兜底
4. .xlsx / .csv / .txt 等其他格式 → 观察→判断→规划→执行→验证的自适应解析（见 `attachment-parsing-guide.md` §六），不预设脚本
5. 找到来源且值一致 → `SOURCE_FOUND`，`issue_type = null`（在 Step 2.5 中按 SOURCE_FOUND 无问题处理，不展示到差异报告）
6. 找到来源但值不一致 → `VALUE_MISMATCH`
7. 解析尝试失败（乱码/结构异常/无可用工具）→ `PARSING_INSUFFICIENT`（不是 `SOURCE_MISSING`）
8. 附件中确实无此数据 → `SOURCE_MISSING`，`issue_type = SOURCE_MISSING`

> **已废弃**：不再使用 `REPORT_INFO_NOT_SUPPORTED_BY_ELN`。附件中找到 + 一致 → `SOURCE_FOUND` + `null`，自然地通过 Step 2.5 过滤。

### 10. 正文参数追溯

正文段落中的参数与表格参数**独立追溯**。即使正文中某参数的值与某张表完全相同，正文也必须单独追溯一次——正文撰写者可能错误引用或抄错表数据。

1. 对 Agent 在 Step 0b.5 中提取的每个正文参数执行来源追溯，流程与表格追溯一致
2. 利用参数值和上下文在可用数据源中搜索
3. 结合原文确认语义匹配
4. `data_source` 标注到子章节级别（如 `§4.4.1 实验材料和设备, 正文段落`）

详细策略见 `body-text-tracing-guide.md`。

---

## 二、来源判定检查清单

找到候选来源后，按以下 8 个维度逐项检查。**不需要打分**——检查的目的是确保没有遗漏关键判断维度，而不是凑分数。

| # | 维度 | 检查问题 | 通过标准 |
|---|------|---------|---------|
| 1 | 值匹配 | 报告值与 ELN 值是否一致（标准化后）？ | 标准化后完全相同 |
| 2 | 单位匹配 | 单位是否一致或可换算？ | 相同单位，或可换算 |
| 3 | 字段语义 | 报告字段名与 ELN 字段名是否同义？ | 字段名相同或确认同义 |
| 4 | 表格上下文 | 报告所在表格与 ELN 来源表格是否对应？ | 表格标题/类型语义一致 |
| 5 | 行上下文 | 行标签（样品名/步骤名）是否匹配？ | 行标签相同或确认同义 |
| 6 | 步骤/区域 | ELN 来源所在的实验步骤是否与报告对应？ | 步骤明确对应 |
| 7 | 对象匹配 | 业务对象（材料/设备/缓冲液）是否相同？ | 对象名称相同 |
| 8 | 路径完整 | source_path 是否定位到具体字段/行？ | 有完整的 component > row > field 路径 |

---

## 三、判定与输出

### 全部通过 → SOURCE_FOUND

8 个维度全部满足，输出 `SOURCE_FOUND`，confidence = `High`。

如果 6-7 个维度满足、1-2 个为"不确定"（如表格上下文 weakly matched、行上下文 partially matched），输出 `SOURCE_FOUND`，confidence = `Medium`。

### 值匹配但其他维度不确定 → SOURCE_UNCERTAIN

值相同，但字段语义弱、表格上下文不明确、或对象匹配无法确认时，输出 `SOURCE_UNCERTAIN`，列出所有候选来源及其不确定的维度。

### 找不到任何匹配 → SOURCE_MISSING

在所有候选 ELN component 中搜索后无匹配，输出 `SOURCE_MISSING`。这不是判"报告错误"，而是"未在当前候选 ELN 中找到来源"。

### 找到来源但值不一致 → VALUE_MISMATCH

字段明确对应但数值/文本不一致。此时不再需要完整的 8 维检查——值和来源的对立已经明确了问题。

### 对象冲突 → 即使值相同也 REJECT

即使值完全相同，如果业务对象冲突（如报告写的是"平衡液"，ELN 中匹配到的却是"淋洗液"），**这不是正确的来源**。继续寻找真正的匹配，不输出该候选。

---

## 四、多候选来源处理

当 ELN 中有 ≥2 个位置都可能对应报告信息时：

1. 对每个候选检查上述 8 个维度
2. 如果只有一个候选全部满足 → SOURCE_FOUND
3. 如果多个候选都满足 → SOURCE_UNCERTAIN，列出所有候选及各自匹配情况
4. 如果所有候选都不满足 → SOURCE_MISSING
5. 如果某个候选对象冲突被 REJECT → 在说明中解释为什么值相同但被拒绝

---

## 五、案例

### 案例 1：全维度匹配 → SOURCE_FOUND

```
报告: Table 5, "pH7.2", Equilibration Buffer
ELN: NB25575-4 > component[3] 缓冲液 grid > row[0], _ReagentName = "pH7.2 20mM PB+100mM NaCl"

检查:
  值匹配:    pH7.2 = pH7.2 ✓
  单位匹配:  相同 ✓
  字段语义:  pH 就是 pH ✓
  表格上下文: 报告缓冲液表 vs ELN 缓冲液 grid ✓
  行上下文:  平衡溶液 row = 平衡溶液 row ✓
  步骤:     Equilibration = Equilibration ✓
  对象匹配:  同一 buffer ✓
  路径完整:  NB25575-4 > comp[3] > ds[0]._ReagentName ✓

→ SOURCE_FOUND, High confidence
```

### 案例 2：值相同但上下文弱 → SOURCE_UNCERTAIN

```
报告: Table 7, "6 min", Residence Time
ELN: NB25575-4 > component[5] 实验过程 editor, 文本中出现 "6"（Flowrate=0.83mL/min 计算得出）

检查:
  值匹配:    6 = 6 ✓
  单位匹配:  相同 ✓
  字段语义:  弱 — 报告是 "Residence Time=6 min"，ELN 只是一个裸数字 "6"
  表格上下文: 不明确 — ELN 文本中无表格上下文
  行上下文:  不明确
  步骤:      部分匹配 — 都在 DBC testing 过程
  对象匹配:  不明确
  路径完整:  部分 — 有路径但无字段名对应

→ SOURCE_UNCERTAIN（值相同但缺少字段/表格/对象语义匹配，不能确认为来源）
```

### 案例 3：值相同但对象冲突 → REJECT

```
报告: Table 5, "pH7.2", Equilibration Buffer
ELN 候选: 缓冲液 grid 中 Wash buffer 行也有 pH7.2

检查:
  值匹配:    pH7.2 = pH7.2 ✓
  行上下文:  Wash ≠ Equilibration ✗
  步骤:      Wash ≠ Equilibration ✗
  对象匹配:  不同 buffer role ✗

→ REJECT（虽然值相同，但 buffer role 冲突，这不是正确的来源）
→ 继续寻找真正的 Equilibration Buffer 来源
```

### 案例 4：字段明确对应但值不同 → VALUE_MISMATCH

```
报告: Table 9, Wash 2, "pH7.2, 20 mM PB, 0.1M NaCl"
ELN: NB25575-7 > component[3] 缓冲液 grid > ds[2], _ReagentName = "pH7.0 20mM PB"

检查:
  表格上下文: 报告缓冲液表 vs ELN 缓冲液 grid ✓
  行上下文:   Wash 2 = Wash 2 ✓
  值匹配:    pH7.2 ≠ pH7.0, 含 NaCl ≠ 不含 NaCl ✗

→ VALUE_MISMATCH（来源明确但值不一致）
```

---

## 六、与 issue-types.md 的关系

本文档回答"如何判断来源是否成立"。

`references/issue-types.md` 回答"将判断结果归入哪个问题类型"。

判断完成后，按 issue-types.md 选择对应的 issue_type 和 severity 输出。
