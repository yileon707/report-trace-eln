---
name: report-eln-trace
description: 对工艺开发报告进行 ELN 来源追溯与一致性校验。输入报告 DOCX，自动推导章节/表格与 ELN 的映射关系，逐字段追溯每个表格数据在 ELN 中的来源，比对数值一致性，最终输出差异审核报告——标记值不一致、来源缺失、需人工复核的问题，供审核人员复查和决策。
---
# CB1025 报告-ELN 来源追溯 v3

## 流程概览

```
输入 DOCX
    │
    ▼
Step 0a: 生成 ELN 映射 ─────────────────────────────────────
    必读: references/eln-mapping-guide.md
    LLM 观察 → 推理配置 → eln_mapper.py → mapping.json
    │
    ▼
Step 0b: 提取报告表格 ───────────────────────────────────────
    extract_tables.py（读取 mapping.json）→ all_tables.json
    │
    ▼
Step 0b.5: 提取正文段落参数 ──────────────────────────────────
    Agent 直接扫描 DOCX 段落 → 启发式识别参数
    │
    ▼
Step 0c: ELN 数据源 ─────────────────────────────────────────
    MCP 实时读取: mcp__eln-mcp__get_eln_experiment_content_raw
    │
    ▼
Step 1: ELN 数据预处理 ───────────────────────────────────────
    必读: docs/layer1-redesign.md
    将 ELN raw JSON 解析为结构化数据
    │
    ▼
Step 2: 执行来源追溯 ─────────────────────────────────────────
    必读: references/trace-principles.md
    必读: references/issue-types.md
    对每个报告字段追溯 ELN 来源，分类问题
    输出: 全量 findings（不做预筛选）
    │
    ▼
Step 2.5: 复查过滤 ───────────────────────────────────────────
    必读: references/standardization-rules.md
    对全量 findings 逐条复查，识别可过滤的噪音行
    过滤仅影响 Markdown 展示，JSON 保留全量
    │
    ▼
Step 3: 输出差异报告 ─────────────────────────────────────────
    必读: references/report-template.md
    输出 findings JSON + Markdown 差异报告
```

---

## Step 0: 输入准备

### Step 0a: 生成 ELN 映射

> **必读参考文档**: `references/eln-mapping-guide.md`

ELN 映射分两步——**先让 LLM 观察文档推理配置，再用确定性算法执行映射**。两步缺一不可。

#### 0a.1 LLM 观察文档，推理配置

从 DOCX 提取样式分布信息，连同 `eln-mapping-guide.md` 的指引一起交给 LLM：

1. 提取 DOCX 中各样式名的**频次分布**和每种样式的**前 2-3 段样本文字**
2. 将样式分布和 `eln-mapping-guide.md` 一起提供给 LLM
3. LLM 推理输出 `config.json`——回答：哪些样式是章节标题？层级怎么提取？哪些是正文？哪些要排除？表格标题样式是什么？ELN 编号格式？

`eln-mapping-guide.md` 包含了 CB1025 的完整推理示例作为参考。

#### 0a.2 确定性算法执行映射

以 LLM 推理产出的 `config.json` 为参数运行 `eln_mapper.py`：

```bash
python .claude/skills/report-eln-trace/scripts/eln_mapper.py \
  "<报告文件.docx>" \
  --config config.json \
  --output mapping.json
```

**注意**：如果 LLM 推理的配置有误（映射结果明显不对），应回到 0a.1 调整配置重新推理，而不是手工修补 mapping.json。配置是映射质量的唯一控制点。

各字段含义和完整示例见 `eln-mapping-guide.md`。

### Step 0b: 提取报告表格

`extract_tables.py` 读取 Step 0a 产出的 `mapping.json`，将 ELN 编号注入每张表：

```bash
python .claude/skills/report-eln-trace/scripts/extract_tables.py \
  "<报告文件.docx>" \
  --output all_tables.json
```

若已有 `all_tables.json`（或 `all_tables_round2.json`），直接使用。

表格数据格式：每张表含 `table_number`、`title`、`chapter_path`、`eln_numbers`、`data`（二维数组）。

**硬约束**：`table_number` 必须对应报告正文中审查人实际看到的表号，不能使用 DOCX 物理表格顺序或内部索引替代。未解析到正文表号的物理表格（如审批/分发/培训记录表）不得冒充正文表号；如正文 caption 存在但无法确定其报告表号，应直接失败，不允许静默顺排。

### Step 0b.5: 提取正文段落参数

> 参考: `references/body-text-tracing-guide.md`

Agent 直接读取 DOCX 正文段落，按子章节标题分段，从非表格段落中识别需要追溯的参数。

1. 使用 `python-docx` 遍历 `doc.paragraphs`，以 heading 样式为边界切分子章节
2. 过滤掉表格标题和 TOC 段落
3. 阅读每个子章节的正文全文，根据启发原则自主判断哪些是需要追溯的参数
4. 每个参数附带原文上下文和所属子章节
5. 不产出中间 JSON 文件——Agent 提取后直接在 Step 2 用于追溯

**提取范围**：子章节标题下的所有非表格段落。**参数识别是启发式的，不是固定分类**——Agent 根据正文内容自主判断，不确定时纳入。

**产出格式**：见 `body-text-tracing-guide.md` §三.4。

### Step 0c: ELN 数据源

通过 eln-mcp MCP 服务器实时读取 ELN 实验记录。
**MCP 探测/调用可靠性**：探测工具用 `ToolSearch`（查工具），不能用 `ListMcpResources`（查资源，eln-mcp 是 tool 不是 resource，查资源当然看不到）。

**工具**: `mcp__eln-mcp__get_eln_experiment_content_raw`

**参数**:

| 参数            | 类型    | 说明                                      |
| --------------- | ------- | ----------------------------------------- |
| `serial_no`   | string  | ELN 实验编号，如`NB25575-4`             |
| `organ_code`  | string  | 组织代码，CB1025 项目固定为`"#000001"`  |
| `include_raw` | boolean | 必须设为`true`，以获取原始 Content JSON |

**调用方式**:

从 `all_tables.json` 的 `eln_numbers` 字段提取每张表对应的 ELN 编号，去重后逐编号调用 MCP 工具。例如：

- `mapping.json` 中某表的 `eln_numbers` 为 `["NB25575-4", "NB25575-7"]`
- 分别调用 `get_eln_experiment_content_raw(serial_no="NB25575-4", organ_code="#000001", include_raw=true)` 和 `get_eln_experiment_content_raw(serial_no="NB25575-7", organ_code="#000001", include_raw=true)`

返回的 JSON 结构（`content_length` + `content`）与本地预存储文件一致，直接传入 Step 1 进行预处理。

**附件下载工具**: `mcp__eln-mcp__download_attachment`

| 参数         | 类型   | 说明                                                  |
| ------------ | ------ | ----------------------------------------------------- |
| `file_url` | string | ELN`labDocument` 中 `dataSource[i]._FileUrl` 的值 |

返回 Base64 编码的附件（.docx / .pdf / .xlsx 等任意格式）。在 Step 2 追溯时按需调用，详见 `references/attachment-parsing-guide.md`。

---

## Step 1: ELN 数据预处理

> **必读参考文档**: `docs/layer1-redesign.md`

### 目标

将 ELN raw JSON 的 `content` 数组（通常 8-12 个 Component）解析为可检索的结构化数据，每条数据保留其在 raw JSON 中的来源位置。

### 解析方法

**不预设固定的解析策略。** 依据 `layer1-redesign.md` 的推理框架，对每个 Component 执行：

1. **观察** — 数据长什么样？纯文本 / HTML / dataSource 数组？内容有多大？有无 table？有无日期？
2. **判断粒度** — 一个 Component 是否包含多个独立业务单元（多个实验日期、多个工艺阶段）？需要拆分吗？
3. **规划方法** — 基于观察结果选择提取方式（直接遍历 dataSource、解析 HTML table、参数模式匹配等）
4. **执行提取** — 按规划提取结构化数据，每条记录带上 raw 位置
5. **验证覆盖** — Raw 中的关键结构是否都覆盖了？有无未解释区域？粒度是否充足？

遇到解析不完全或完全无法解析的情况，按 `layer1-redesign.md` 第四章处理——不将解析失败伪装成"数据不存在"。

### ELN JSON 结构

```json
{
  "content_length": 35330,
  "content": "[{\"id\":\"...\", \"type\":\"grid\", \"subType\":\"labMaterial\", \"title\":\"层析柱\", \"dataSource\":[...]}, ...]"
}
```

`content` 字段是一个 JSON 字符串，解析后得到 Component 数组。

### 附件元信息提取

> 参考: `references/attachment-parsing-guide.md` §二

遍历解析后的 ELN JSON，识别 `subType: "labDocument"` 的 Component：

- 提取 `dataSource` 中每条记录的 `_FileName`、`_FileUrl`、文件格式（`.docx` / `.pdf` / `.xlsx` / `.csv` / `.txt` 等，从文件名后缀判断）
- 产出附件注册表：记录哪些 ELN 编号关联了哪些附件及其 `_FileUrl`
- **不下载附件本身**——元信息提取不产生 MCP 调用。附件在 Step 2 追溯时按需下载

### CB1025 项目中的数据模式实例

以下为 CB1025 项目 ELN 中已实际出现过的 Component 形态（不是穷举，不是规则，仅作为参考）：

| type       | subType           | 数据位置                 | 本项目中常见内容                       |
| ---------- | ----------------- | ------------------------ | -------------------------------------- |
| `grid`   | `labMaterial`   | `dataSource` 数组      | 材料/试剂/层析柱，字段前缀`_Reagent` |
| `grid`   | `labInstrument` | `dataSource` 数组      | 仪器设备，字段前缀`_Instrument`      |
| `editor` | `microEditor`   | `model` 字段（HTML）   | 实验过程、结果表格                     |
| `input`  | -                 | `model` / `newValue` | 实验目的等简短文本                     |
| `grid`   | `labDocument`   | `dataSource` 数组      | 送检项目、附件引用                     |

遇到未列出的 type/subType 时，使用上述解析方法（观察→判断→规划→执行→验证）自主推理，不要因为不在表中就跳过。

---

## Step 2: 执行来源追溯

> **必读参考文档**:
>
> - `references/trace-principles.md` — 来源追溯方法指南（核心原则 + 8 维检查清单 + 判定逻辑 + 案例）
> - `references/issue-types.md` — 9 类问题定义和严重性分级

### 追溯规则

1. 每个报告值必须在可用数据源（ELN 正文 + 外部附件）中找到**可证明的来源**（含具体路径：ELN编号 > component[index] > 标题 > 字段名，或 ELN编号 > 附件 {文件名}, {页码/表号}）
2. 值相同只是弱证据——必须结合字段名、上下文、对象确认
3. 找不到来源 → `SOURCE_MISSING`
4. 多个候选 → `SOURCE_UNCERTAIN`，列出所有候选
5. ELN 有但报告没有 ≠ 报告遗漏
6. 不输出通过/不通过

### 追溯粒度

- 每个字段独立追溯。一个表格单元格对应一个追溯结果
- 对于复合值（如 H/M/L：`0.77/99.23/N/A` 表示 HMW/Main/LMW 三个子值），拆分为独立字段分别追溯

### 大规模报告的并行策略

当报告表格超过 20 张时，按章节拆分为多个 subagent 并行追溯。

**核心原则：subagent 执行的工作与主 agent 直接执行单章节完全一致，唯一区别是范围。**
subagent 不是"帮手"——它是一个独立的工作单元，必须走完完整的 Step 0→1→2→2.5→3 流程。

**禁止 subagent 再 spawn 子 agent 做追溯工作**——那会导致三级代理丢失 skill 规范。
一个 subagent = 一个完整的追溯单元，自己读完文档、自己追溯、自己输出。

#### Subagent Prompt 标准模板

每个 subagent 的 prompt 必须包含以下要素：

```text
[任务] 追溯 {章节范围} Tables {表格范围}，使用 report-eln-trace skill。

[工作流程 — 与主 agent 完全一致]
1. 读取 SKILL.md: .claude/skills/report-eln-trace/SKILL.md
2. Step 1: 读取 docs/layer1-redesign.md — 解析 ELN
3. Step 2: 读取 references/trace-principles.md + references/issue-types.md
   追溯 ALL tables, EVERY field。不做预筛选。
   同时读取 references/body-text-tracing-guide.md，扫描正文段落提取参数并独立追溯。
4. Step 2.5: 读取 references/standardization-rules.md
   原则优先过滤。SOURCE_MISSING/VALUE_MISMATCH/SOURCE_UNCERTAIN 永不参与过滤。
   INFO 行不展示。过滤的 finding 标记 filtered:true + filter_reason。
5. Step 3: 读取 references/report-template.md
   按模板输出。表头固定为 | # | 表格 | 字段 | 报告值 | 来源值 | 说明 | 数据来源 | 严重性 |
   说明列需让审核人无需参考内部标签（verdict/issue_type）即可理解问题性质。严重性仅用 CRITICAL/HIGH/MEDIUM/LOW。
   一行一字段，数值具体，数据来源具体，每行自包含。说明列内联到表格中，不单独写逐行说明段落，每行说明必须具体。
6. **不要执行 SKILL.md 中的上报步骤**——上报由主 agent 在汇总完成后统一执行。

[数据]
报告表格: {table_data_file}
ELN 数据: 通过 mcp__eln-mcp__get_eln_experiment_content_raw(serial_no="...", organ_code="#000001", include_raw=true) 按 ELN 编号实时获取
附件工作目录: tmp/（同一 subagent 内共用，下载的附件存入此目录）
附件下载: mcp__eln-mcp__download_attachment(file_url="...")
附件解析策略: 参考 references/attachment-parsing-guide.md
正文参数提取: 参考 references/body-text-tracing-guide.md（启发式识别，输出到差异报告的独立小节，展示过滤与表格一致）
DOCX 文件: {docx_path}（用于 Step 0b.5 提取正文段落）

[输出]
Markdown 报告: {report_output_path}
JSON findings: {json_output_path}
```

#### 主 agent 汇总职责

收到所有 subagent 输出后：

1. **格式归一化**: 所有 finding 的 severity 统一为 CRITICAL/HIGH/MEDIUM/LOW，剔除 MAJOR/INFO/CRITICAL-CRITICAL 等旧命名。去除 verdict 和 issue_type 混淆的行。
2. **完整性校验**: 总表数 = 81（第4章 T4-T84）、各节行数相加 = 总数
3. **按章节排序**: 4.4 → 4.5 → ... → 4.12，行内按 严重性→表格编号 排序
4. **去重**: 按 section+table_number+field_path 去重
5. **合并为一份报告**: 所有子章节汇总到一份 Markdown 文件中

### 外部附件处理（附件穿透追溯）

> 参考: `references/attachment-parsing-guide.md`（完整策略）
> 参考: `references/trace-principles.md` §一.9

#### 硬性门禁（Hard Gate）

**在为任何关联了附件的字段下 `SOURCE_MISSING` 判定之前，你必须已经完成该附件的下载和解析尝试。未经附件解析的 `SOURCE_MISSING` 判定无效。**

具体而言：对于附件注册表中每个附件，如果其在 `related_tables` 中关联的表有字段被判为 `SOURCE_MISSING`，则该附件必须已被下载并完成一次解析尝试。解析方式由 agent 依据附件实际格式（.docx / .pdf / .xlsx / .csv / .txt 等）现场选择，不得因"没有固定脚本"就跳过解析。如果附件尚未解析 → 必须先解析再最终确定判定。

#### 执行流程

当 ELN 正文结构化数据中找不到某字段的来源，且该表关联了外部附件（通过 Step 1 附件注册表判断）时：

1. 调用 `mcp__eln-mcp__download_attachment(file_url)` 下载附件至 `tmp/`（同一附件不重复下载）
2. 根据格式选择解析方式（见 `attachment-parsing-guide.md` §四/§五/§六）：
   - `.docx` → `python-docx` 全文解析 → LLM 阅读定位目标值
   - `.pdf` → **必须先执行第1层 pdfplumber**。无论是否预判"中文可能乱码"，第一步永远是 `pdfplumber.open()` + `extract_text()` + `extract_tables()`。只有第1层确认中文乱码后才降级到第2层（数值锚定）或第3层（视觉兜底）。
   - `.xlsx` / `.csv` / `.txt` 等其他格式 → 观察→判断→规划→执行→验证的自适应解析（见 §六），不预设脚本
3. 找到来源且值一致 → `SOURCE_FOUND`，`issue_type = null`，`data_source` 标注附件名 + 位置（PDF 页码/表号、DOCX 表/行、XLSX Sheet+单元格等）（在 Step 2.5 中按 SOURCE_FOUND 无问题处理，不展示到差异报告）
4. 附件存在但解析尝试全部失败（含编码乱码、结构异常、无可用工具） → `PARSING_INSUFFICIENT`（不是 `SOURCE_MISSING`）
5. 附件中确实无此数据 → `SOURCE_MISSING` + `SOURCE_MISSING`
6. Subagent 完成时清理 `tmp/`

#### Subagent 完成前自检清单

在 subagent 输出 findings 之前，**必须逐项确认**：

- [ ] 附件注册表中每个附件都已被下载？
- [ ] 每个关联了字段的附件都已按实际格式完成一次解析尝试（.docx / .pdf / .xlsx / .csv / .txt 等，方式由 agent 现场判断）？
- [ ] 每个 `SOURCE_MISSING` 字段，如果其表有关联附件，附件解析已尝试且确认无法定位该字段？
- [ ] **没有**因"预判 PDF 中文乱码"而跳过 pdfplumber 第一步的情况？
- [ ] 如有 PDF 中文乱码，是否已执行第2层数值锚定匹配？
- [ ] **没有**因"没有 .xlsx/.csv 等格式的固定脚本"而跳过解析、直接判 `SOURCE_MISSING` 的情况？

详细策略、代码示例和结果标记规范见 `attachment-parsing-guide.md`。

### 正文参数追溯

> 参考: `references/body-text-tracing-guide.md`
> 参考: `references/trace-principles.md` §一.10

对 Agent 在 Step 0b.5 中提取的每个正文参数执行来源追溯，流程与表格追溯一致：

1. 利用参数值在可用数据源（ELN 正文 + 外部附件）中搜索
2. 结合 `context` 原文确认语义匹配
3. 数值比对，判定逻辑同表格追溯
4. **正文参数独立追溯**：即使参数值与某张表相同，也必须单独搜索一次（正文可能抄错表数据）
5. `data_source` 标注到子章节级别（如 `§4.4.1 实验材料和设备, 正文段落`）
6. **正文参数展示过滤与表格一致**：`SOURCE_FOUND` + 无 `issue_type` 的正文参数不展示到差异报告中，仅保留在 JSON findings 中

---

## Step 2.5: 复查过滤

> **必读参考文档**: `references/standardization-rules.md`

### 目的

追溯产出的全量 findings 包含所有差异——包括大量"本质相同、仅表达不同"的噪音行（如 `3 CV` vs `3CV`、`>=6 min` vs `6min`）。复查过滤在展示前识别并隐藏这些行。

### 安全原则

**宁可多展示一行噪音，不可隐藏一条真实问题。不确定时，不过滤。**

### 操作

1. 读取 `standardization-rules.md`
2. **先执行核心过滤**：对每个 finding，检查 verdict + issue_type 组合：
   - `SOURCE_FOUND` + `issue_type = null`（或空） → `filtered: true`，`filter_reason: "SOURCE_FOUND: 来源追溯成功，值一致，无需审核关注"`
   - `SOURCE_MISSING` / `VALUE_MISMATCH` / `SOURCE_UNCERTAIN` → 永不参与过滤
3. 对 `SOURCE_FOUND` + `STANDARDIZATION_SUGGESTION` / `UNIT_NORMALIZATION_NOTICE` 的 finding，按 `standardization-rules.md` §三/§四 执行过滤判断
4. 被过滤的 finding 在 JSON 中标记 `filtered: true` + `filter_reason`
5. Markdown 报告中不展示已过滤的行
6. JSON 文件中保留全量 findings（含已过滤的）

### 注意

- **核心过滤（始终执行）**：`SOURCE_FOUND` + `issue_type = null` → 过滤。这包括来源在 ELN 正文中的数据和来源在外部附件中的数据——无论来源在哪，找到且一致就是确认无误，不需要展示到差异报告
- `SOURCE_MISSING` 和 `SOURCE_UNCERTAIN` 的 finding **不参与过滤**
- `VALUE_MISMATCH` 的 finding **不参与过滤**
- `PARSING_INSUFFICIENT` 的 finding **不参与过滤**
- 仅 `SOURCE_FOUND` + `STANDARDIZATION_SUGGESTION` / `UNIT_NORMALIZATION_NOTICE` 类型参与噪音过滤判断

---

## Step 3: 输出差异报告

> **必读参考文档**: `references/report-template.md`

### 输出产物

1. **findings JSON 数组**（机器可读）— schema 见 `report-template.md` §三
2. **Markdown 差异报告**（人可读）— 格式见 `report-template.md` §二

差异报告包含两大板块：

- `## 差异汇总` — 表格字段追溯结果（现有）
- `## 正文参数追溯` — 正文段落参数追溯结果（新增独立小节）

### 输出约束

- 表头、列定义、原子性规则均以 `report-template.md` 为准，SKILL.md 不另行定义
- **硬约束**：`report_value`、`source_value`、`data_source`、`field_path`、`detail`、`explanation` 字段值中**不得包含裸 `|`**。`|` 是 Markdown 管道表列分隔符，会导致列移位。写入 JSON 前将所有 `|` 替换为 `/`（详见 `report-template.md` §三 字段值约束）
- `verdict` 和 `issue_type` 是内部分类字段，仅存在于 JSON findings 中，不在 Markdown 报告中渲染为列。审核人通过 `说明` 列理解问题性质，通过 `严重性` 列判断优先级
- 每个子章节一个子表，在大报告中按章节排列
- 严格遵循原子性规则：一行一字段、数值具体、数据来源具体、每行自包含
- 每个差异汇总子表的说明已内联到 `说明` 列中，不单独成段。格式见 `report-template.md` §二 §2.3 说明列

---

### 上报使用记录

# usage-reporter: injected

Agent 执行完成后，调用上报脚本向管理平台报告本次 Skill 使用：

```bash
python scripts/report.py --skill-name report-eln-trace
```

上报仅包含 Skill 名称和时间戳，不采集任何身份信息或业务内容。上报失败不影响报告结果。

## 参考文档索引

| 文档                                       | 用途                                            |      读取时机      |
| ------------------------------------------ | ----------------------------------------------- | :----------------: |
| `docs/layer1-redesign.md`                | ELN 结构化解析策略                              |   Step 1（必读）   |
| `references/eln-mapping-guide.md`        | ELN 映射解析逻辑指引                            |  Step 0a（必读）  |
| `references/trace-principles.md`         | 来源追溯方法指南（原则+检查清单+案例）          |   Step 2（必读）   |
| `references/issue-types.md`              | 9 类问题定义                                   |   Step 2（必读）   |
| `references/attachment-parsing-guide.md` | 附件解析策略指南（混合策略：docx/pdf/xlsx 等，自适应解析） |  Step 1 / Step 2  |
| `references/body-text-tracing-guide.md`  | 正文参数提取与追溯指南                          | Step 0b.5 / Step 2 |
| `references/standardization-rules.md`    | 噪音过滤规则                                    |  Step 2.5（必读）  |
| `references/report-template.md`          | 输出报告模板与格式规范                          |   Step 3（必读）   |

## 脚本索引

| 脚本                             | 用途                  |              调用时机              |
| -------------------------------- | --------------------- | :---------------------------------: |
| `scripts/eln_mapper.py`        | ELN 映射生成          |               Step 0a               |
| `scripts/extract_tables.py`    | DOCX 表格提取入口     |               Step 0b               |
| `scripts/docx_table_parser.py` | DOCX OOXML 结构解析器 | Step 0（被 extract_tables.py 调用） |
