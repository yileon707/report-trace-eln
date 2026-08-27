# 附件解析策略指南

> **Step 1 / Step 2 参考文档**。指导 Agent 如何从 ELN 外部附件（.docx / .pdf / .xlsx / .csv / .txt 等任意格式）中提取数据。
> 核心原则：**文本优先 → 数值锚定 → 视觉兜底**，按需逐层降级，不浪费 token；对未覆盖格式按 §六 自适应推理，不预设脚本。

---

## 一、何时触发附件解析

追溯某字段时，满足以下**全部条件**才触发附件下载和解析：

1. 在 ELN 正文结构化数据中**未找到**目标字段的来源
2. 该表在附件注册表（Step 1 产出）中**有关联附件**
3. 附件的 `_FileUrl` 可获取

不满足任一条件 → 不触发，按 `SOURCE_MISSING` 处理。

---

## 二、附件元信息提取（Step 1 执行）

在 Step 1 解析 ELN JSON 时，遍历 `subType: "labDocument"` 的 Component：

### 提取内容

从 `dataSource` 数组中每条记录提取：

| 字段 | 说明 | 示例 |
|------|------|------|
| `_FileName` | 附件文件名 | `CBT-LS-TR251229-2333 ...实验报告.docx` |
| `_FileUrl` | 附件下载地址 | `/document/org000001/u3869/attachment/...docx` |
| 格式 | 从文件名后缀判断 | `.docx` / `.pdf` / `.xlsx` / `.csv` / `.txt` 等 |

### 产出：附件注册表

```json
{
  "NB25575-18": [
    {
      "file_name": "CBT-LS-TR251229-2333 ...实验报告.docx",
      "file_url": "/document/org000001/u3869/attachment/20260108/bb2710bd-...docx",
      "format": "docx",
      "related_tables": ["T53", "T54", "T55", "T56", "T57"]
    },
    {
      "file_name": "CBT-LS-TR260104-2400 ...TFF膜包实验报告.pdf",
      "file_url": "/document/org000001/u3869/attachment/20260108/582a245d-...pdf",
      "format": "pdf",
      "related_tables": ["T58", "T59", "T60", "T61", "T62", "T63"]
    }
  ]
}
```

### 约束

- **不下载附件本身**——元信息提取不产生 MCP 调用
- `related_tables` 从该 ELN 在 `mapping.json` 中关联的表格推断

---

## 三、附件下载（Step 2 按需触发）

调用 MCP 工具：

```
mcp__eln-mcp__download_attachment(file_url="{_FileUrl值}")
```

### 返回内容

Base64 编码的文件内容。解码后写入 `tmp/{文件名}`。

### 生命周期

1. Subagent 追溯开始 → 创建 `tmp/`
2. 首次需要某附件 → `download_attachment` → Base64 解码 → 写入 `tmp/`
3. 同一 subagent 内后续字段需要同一附件 → 检查 `tmp/` 已有 → 直接复用
4. Subagent 追溯完成 → 清理 `tmp/`

---

## 四、.docx 解析策略

### 工具

`python-docx`

### 步骤

```python
from docx import Document
import base64

# 1. 下载（如 tmp/ 中已有则跳过）
# result = mcp__eln-mcp__download_attachment(file_url="...")
# with open('tmp/{文件名}', 'wb') as f:
#     f.write(base64.b64decode(result['data']))

# 2. 解析
doc = Document('tmp/{文件名}')

# 3. 提取全文段落
for p in doc.paragraphs:
    text = p.text.strip()
    if text:
        # 将段落文本放入上下文供 LLM 阅读

# 4. 提取所有表格
for i, table in enumerate(doc.tables):
    for row in table.rows:
        cells = [cell.text.strip() for cell in row.cells]
        # 将表格行放入上下文供 LLM 阅读
```

### 定位目标值

LLM 阅读全文段落 + 表格后，搜索目标字段的报告值（如 `507.1`、`35 psi`、`Viruclear PDT`）。

### text_quality

`.docx` 始终为 `FULL`——中文可读，表格结构完整。

### data_source 格式

```
{ELN编号} > 附件 {文件名}, {段落/表格位置}
```

示例：`NB25575-18 > 附件 CBT-LS-TR251229-2333 ...docx, Table[4] Row[1]`

---

## 五、.pdf 解析策略（三层降级）

策略：逐层降级，每一层只在上一层失败时才触发。

---

### ⚠️ 第1层：pdfplumber 文本提取（强制第一步）

**无论你是否预判该 PDF 有中文编码问题，第一步永远是执行 pdfplumber 提取。禁止在未执行 pdfplumber 的情况下基于"PDF 中文可能乱码"的预判跳过解析。**

```python
import pdfplumber

with pdfplumber.open('tmp/{文件名}') as pdf:
    for i, page in enumerate(pdf.pages):
        text = page.extract_text()
        tables = page.extract_tables()
        # 将文本和表格放入上下文供 LLM 阅读
```

#### 中文可读性判断

检查提取文本中的中文字符（Unicode 范围 U+4E00–U+9FFF）：

- 中文字符集中在 U+4E00–U+9FFF 区域 → 该页中文**可读** → LLM 直接阅读理解
- 中文字符分散在非汉字区域（如 U+315C `ㅜ`、U+00XX 控制符）→ 该页中文**乱码** → 进入第2层

> **注意**：即使中文乱码，数字和表格结构通常仍可正常提取。第1层的产出（数值 + 表格行列）是第2层数值锚定匹配的输入——**第1层永远不会白跑**。

#### 背景：为什么 WPS PDF 中文可能乱码

WPS 生成的 PDF 使用 Identity-H CMap 嵌入中文字体，但 ToUnicode 映射表只包含 58 个 ASCII 符号，**汉字字形码 → Unicode 的映射从未写入 PDF**。因此中文在文本提取时可能乱码，但数字和英文可正常提取。这是 PDF 生成时数据丢失，不可修复。

已验证案例：WPS 生成的 PDF 中，汉字 `京`（U+4EAC）的字形码是 `0x4EA5`，但 ToUnicode CMap 无此映射。pdfplumber 将 `0x4EA5` 直接当作 Unicode 码点 → 输出 `亅`（U+4EA5，一个罕见汉字），而非 `京`。因此乱码时提取的"中文"实际是**随机 Unicode 字符**。

**关键教训**：不要因为知道这个背景就跳过第1层。CB1025 项目中 CBT-LS-TR260104-2400.pdf（TFF 膜包实验报告）曾被误判为"WPS PDF 必然乱码"而跳过，事后验证 pdfplumber 可提取全部表格结构和数值，13 页中有 4 页包含可直接用于追溯的关键数据表。**先跑 pdfplumber，再根据实际结果决定是否降级。**

---

### 第2层：数值锚定匹配

当第1层发现中文乱码时，**不对中文表头做语义理解**，改用数值匹配：

1. 从报告字段中提取**目标数值**（如报告值 `507.1`、`35 psi`、`96.3%`）
2. 在 pdfplumber 提取的文本中 grep 这些数值
3. 找到匹配 → 提取数值所在**行的上下文**（同行其他数值、前后可读文字）
4. 结合表格位置（第几页、表格序号）推断数值含义
5. 能确认对应关系 → `SOURCE_FOUND`
6. 不能确认（如多个相同数值、无上下文可推断含义）→ 进入第3层

#### 示例

报告 T55"起始通量 = 507.1 LMH"：
- 在 PDF 文本中找到 `507.1`，同行还有 `95.5`、`222.2`、`5`、`498.6`、`793.6`、`99.5`
- 这些数值的**组合模式**与 T55 其他字段（过滤时间 95.5、过滤体积 222.2、通量衰减 5%、结束通量 498.6、载量 793.6、回收率 99.5）完全对应
- → 交叉验证通过 → `SOURCE_FOUND`

---

### 第3层：多模态视觉兜底

**仅对包含未命中字段的乱码页面执行**，不是整份 PDF 所有页面都渲染。

```python
import fitz  # PyMuPDF

doc = fitz.open('tmp/{文件名}')
page = doc[page_num]  # 0-indexed，仅渲染含未命中字段的页面
mat = fitz.Matrix(150/72, 150/72)  # 150 DPI
pix = page.get_pixmap(matrix=mat)
pix.save('tmp/page_{page_num+1}.png')
doc.close()
```

将 PNG 图片放入上下文，利用多模态视觉能力直接阅读图片中的中文文字和表格。

- 成功提取 → `SOURCE_FOUND`，`data_source` 标注附件名 + 页码
- 仍无法确认 → `PARSING_INSUFFICIENT`

**约束**：
- 只在第2层数值锚定失败后才触发，不提前渲染
- 每次只渲染含目标字段的页面（通常 1-3 页），不渲染全部

### 页码校正（PDF 专有）

**问题**：pdfplumber 和 fitz 使用物理页码（封面=第1页），但中文技术报告的封面和目录通常不计入正文页码。文档自身的可见页码（如页脚"第X页 共Y页"）与物理页码存在固定偏移。

**方法**：在提取文本后，检查每页开头或结尾是否嵌入了可见页码标记：

```
可见页码模式：
  中文: "第X页 共Y页" / "第X页" / "Page X of Y"
  英文: "Page X of Y" / "Page X"
```

1. 在 pdfplumber 提取的文本中搜索上述模式
2. 建立物理页码 → 可见页码的映射表
3. 若某页有可见页码：`data_source` 使用 **可见页码**（如 `第2页 表1`）
4. 若某页无可见页码（如封面、目录）：`data_source` 使用物理页码并标注 `物理第N页`
5. 若整个 PDF 都无可识别页码：全部使用物理页码

**示例**：

```
物理第1页  →  无可见页码  →  data_source: "封面"
物理第2页  →  无可见页码  →  data_source: "目录"
物理第3页  →  "第1页 共11页"  →  data_source: "第1页"
物理第4页  →  "第2页 共11页"  →  data_source: "第2页 表1"
```

**注意**：偏移量不是固定的（可能是 +1、+2 或 +3），必须从实际提取的文本中动态判断，不能假设固定偏移。

### .docx 页码说明

`.docx` 是流式格式，没有固有的"页"概念——分页取决于渲染引擎（Word/WPS）的纸张设置和字体大小，不同环境打开可能产生不同分页。`python-docx` 无法获取页码。

因此 `.docx` 附件的数据来源**不使用页码**，而是用**表格序号 + 行号**（如 `Table[4] Row[1]`）或**段落位置 + 章节标题**（如 `§3.1 实验材料, 第2段`）定位。

---

## 六、其他格式（.xlsx/.csv/.txt 等）的自适应解析引导

> 本节沿用 `docs/layer1-redesign.md` 的自适应推理理念：**不预设固定脚本，Agent 观察文件实际格式与内容后自主选择解析方式。**

### 为什么需要这一节

ELN 附件并非只有 .docx 和 .pdf。实测 CB1025 项目 13 个 ELN 共 101 个附件：99 个 PDF、1 个 DOCX、1 个 XLSX。那个 XLSX（`CB1025&CB1026动态结合载量测试-251024update.xlsx`，挂在 NB25575-4 下）承载报告 T7「DBC测试实验条件」的原始数据——**数据只在它里面、不在 ELN 正文里**。若因"没有 .xlsx 解析脚本"就跳过，会把本应 `SOURCE_FOUND` 的字段误判为 `SOURCE_MISSING`。

**结论：遇到任何格式的附件，都必须先观察再解析，不得因"没有固定脚本"就跳过。**

### 推理闭环

与非 .docx/.pdf 附件打交道时，沿用与 ELN 正文解析一致的闭环（见 `layer1-redesign.md`）：

```
观察格式与结构 → 判断粒度 → 规划提取方式 → 执行提取 → 验证覆盖
      ↑                                              │
      └────────────── 覆盖不足时调整方式重试 ──────────────┘
```

### Step A：观察格式与结构

下载附件后，先不急着写解析代码。回答三个问题：

1. **文件真实格式是什么？** 看后缀和文件头（magic bytes）。注意：`.xlsx` 本质是 zip 包（内含 `xl/worksheets/sheet*.xml`、`xl/sharedStrings.xml`）；`.csv`/`.txt` 是纯文本，要留意编码（UTF-8 / GBK）和分隔符（逗号 / 制表符）。
2. **内容结构是什么？** 有几个 sheet？有无表头行？有无合并单元格？数值是直接存 cell 还是存在 sharedStrings？是单表还是多表上下堆叠？
3. **目标数据在哪？** 哪个 sheet / 哪几行哪几列承载报告字段对应的原始数据？

**观察时注意**：不要因为后缀 `.xlsx` 就假设"标准一张表"，也不要因为 `.csv` 就假设"逗号分隔、UTF-8"。一切以实际内容为准。

### Step B：判断粒度

一个工作表里可能混有多个业务单元（例如一张 DBC 测试 sheet 里同时有"实验条件表"和"结果数据表"）。判断是否需要按区域拆分定位：

- 多个物理表上下堆叠在同一 sheet
- 表头出现在数据行中间（多段表）
- 合并单元格把逻辑表拆成视觉块

结构单一、目标值位置清晰时直接提取；否则先划定目标区域再提取。

### Step C：规划提取方式

根据观察结果选择工具与方法。以下是**可选工具箱**——只是提示，不是必须调用的脚本，由 Agent 现场决定用哪个、怎么组合：

| 格式 | 可选工具 / 方法 | 提示 |
|------|---------------|------|
| `.xlsx` | `openpyxl`、`pandas.read_excel` | 用 `load_workbook(data_only=True)` 读公式计算值；遍历 `ws.merged_cells.ranges` 处理合并单元格；字符串值 openpyxl 已自动从 sharedStrings 解析 |
| `.xlsx`（结构异常时） | 直接解包 zip，解析 `xl/worksheets/sheet*.xml` + `xl/sharedStrings.xml` | 当 openpyxl 结果异常时兜底，按行列坐标还原原始 cell |
| `.csv` | Python `csv` 模块、`pandas.read_csv` | 先探测分隔符和编码（`csv.Sniffer` 或读前几行观察）；留意字段内嵌逗号/引号 |
| `.txt` | 按行读取、正则 | 观察是固定宽度、Tab 分隔还是键值对；提取数值 + 上下文语义 |

**Agent 自主决定用什么工具、按什么顺序。** 上表是已见过的有效方式，不是限制——遇到新形态可从基本原理推理新方法。

### Step D：执行提取

按规划执行。每条提取结果记录：

- 提取了什么值
- 该值在附件中的位置（sheet 名 + 单元格/行列坐标，或段落/行号）
- 该值的语义标签（"上样载量"、"DBC 载量"等）

执行中发现规划不适用（例如假设 sheet1 有目标值、实际在 sheet3），回到 Step C 调整。

### Step E：验证覆盖

提取完成后自检：

1. **结构守恒**：文件里的 N 个 sheet / 逻辑表，是否都定位到目标所在处？
2. **关键数值不遗漏**：报告字段对应的数值是否都被找到？
3. **未解释区域**：是否有被跳过的 sheet 或区域？它们是什么？
4. **结构陷阱**：`.xlsx` 的 sharedStrings、合并单元格、公式值是否处理正确？`.csv`/`.txt` 的编码、分隔符是否判断正确？

### data_source 标注格式

找到来源后，`data_source` 统一写为：

```
{ELN编号} > 附件 {文件名}, {Sheet名/表} {单元格/行列位置}
```

示例：
- `NB25575-4 > 附件 CB1025&CB1026动态结合载量测试-251024update.xlsx, Sheet1 C2`（单元格）
- `NB25575-4 > 附件 {…}.xlsx, Sheet"DBC结果" 第3行 载量列`（表位置）
- `NB25575-4 > 附件 {…}.csv, 第12行`（行号）

位置越具体越好——审核人要能据此直接定位到原始 cell / 行。

---

## 七、结果标记规范

| 场景 | verdict | issue_type | data_source 格式 |
|------|---------|------------|-----------------|
| 附件中找到明确来源，数值一致 | `SOURCE_FOUND` | `null` | `{ELN} > 附件 {文件名}, {位置}` |
| 附件中找到来源但数值不一致 | `VALUE_MISMATCH` | `VALUE_MISMATCH` | `{ELN} > 附件 {文件名}, {位置}` |
| 附件存在，解析尝试失败（乱码/结构异常/无可用工具） | `SOURCE_MISSING` | `PARSING_INSUFFICIENT` | `{ELN} > 附件 {文件名}（{格式}解析失败：{原因}，需人工查看）` |
| 附件存在，但在附件中找不到目标数据 | `SOURCE_MISSING` | `SOURCE_MISSING` | `{ELN} > 附件 {文件名}（未找到对应数据）` |
| 附件为未知/未覆盖格式 | `SOURCE_UNCERTAIN` | `NEED_HUMAN_REVIEW` | `{ELN} > 附件 {文件名}（格式 .xxx 未覆盖，需人工查看）` |
| 附件不可下载（MCP 调用失败） | `SOURCE_MISSING` | `SOURCE_MISSING` | `外部附件 {文件名}（下载失败）` |

> `{位置}` 按附件格式写：PDF 用 `第N页 Table[M]`，DOCX 用 `Table[M] Row[N]` 或段落位置（见 §四），XLSX 用 `Sheet{名} {单元格/行列}`，CSV/TXT 用行号（见 §六）。

**关键规则**：
- `PARSING_INSUFFICIENT` ≠ `SOURCE_MISSING`：前者知道数据在哪但取不出来，后者不知道数据在哪
- `PARSING_INSUFFICIENT` 的 `detail` 字段必须写明**哪个附件的哪一页/哪个 sheet/哪一行**以及**为什么取不出来**
- **未知/未覆盖格式绝不静默落 `SOURCE_MISSING`**：能识别格式但解析失败 → `PARSING_INSUFFICIENT`；无法识别格式、无从下手 → `NEED_HUMAN_REVIEW`。两者都保留"数据可能在此，只是自动提取能力不足"的信号，交由人工复查
- **附件中找到且数值一致 → `verdict = SOURCE_FOUND`, `issue_type = null`**，在 Step 2.5 中按 `SOURCE_FOUND` 无问题处理，不展示到差异报告。`数据来源` 列已记录出处
- ⛔ **已废弃**：`REPORT_INFO_NOT_SUPPORTED_BY_ELN`。附件来源 + 值一致不再是"问题"

---

## 八、参考：已验证的 ELN 附件清单

以下为 CB1025 项目中已验证可下载和解析的附件：

| ELN | 附件 | 格式 | 页数 | 中文可读 | 数值匹配率 | 关联报告表 |
|-----|------|:---:|:---:|:---:|:---:|------|
| NB25575-18 | CBT-LS-TR251229-2333 纳滤实验报告 | .docx | — | ✅ | 100% (10/10) | T53-T57 |
| NB25575-18 | CBT-LS-TR260104-2400 TFF膜包实验报告 | .pdf | 13 | ❌ (WPS) | 73% (11/15) | T58-T63 |
| NB25575-18 | CB1025-DSP-060 SEC检测报告 | .pdf | 25 | ⚠️ (英文为主) | — | T56/T61/T72 |
| NB25575-18 | CB1025-DSP-062 HCP检测报告 | .pdf | — | ⚠️ | — | T56/T61/T72 |
| NB25575-4 | CB1025&CB1026动态结合载量测试-251024update.xlsx | .xlsx | — | ✅ | — | T7 |

> 此表为经验数据，不替代运行时判断。遇到新附件时仍需按 §四/§五/§六 策略自主解析。
