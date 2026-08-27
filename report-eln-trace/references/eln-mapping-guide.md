# ELN 映射解析逻辑指引

> 本文档引导 LLM 观察报告 DOCX，推理出适配当前文档的 ELN 映射配置。
> 配置产出后，确定性算法执行两阶段映射，无需 LLM 再次参与。

---

## 一、目标

从 DOCX 中自动推导两个映射关系：

- **章节 → ELN**：哪个报告章节的内容来自哪个 ELN
- **表格 → ELN**：哪张报告表的数值可以在哪个 ELN 中找到原始记录

## 二、LLM 观察阶段

### 输入

向 LLM 提供：

1. 文档的**样式分布**——各样式名、出现频次
2. 每种样式的**样本段落**——前 2-3 段文字内容
3. 若干完整段落样本——包含 ELN 编号声明的段落

### LLM 需要推理的内容

```
Q1: 哪些样式名是章节标题？层级如何从样式名中提取？
    → 观察: 样式名分布，找有层级规律的命名模式（如 QA1-3级标题、Heading 2）
    → 输出: heading_pattern (正则), level_extraction (正则，含捕获组), levels 示例

Q2: 哪些样式是正文段落（ELN 声明会出现的段落样式）？
    → 观察: 出现频次最高的正文样式
    → 输出: body_styles (数组)

Q3: 哪些样式需要排除（目录、页码、页眉页脚等不含实际内容的样式）？
    → 观察: TOC 样式、toc 前缀的样式
    → 输出: exclude_styles (数组)

Q4: ELN 编号的格式是什么？
    → 观察: 样本段落中的编号模式
    → 输出: eln_number_regex (正则字符串)

Q5: ELN 声明段落中常见的关键词有哪些？
    → 观察: 样本段落中伴随编号出现的上下文词
    → 输出: eln_keywords (数组)。如果该文档的 ELN 声明没有固定关键词模式，可为空数组
```

### 配置输出格式

```json
{
  "heading_pattern": "^QA1-\\d+级标题$",
  "level_extraction": "QA1-(\\d+)级标题",
  "body_styles": ["QA1-正文"],
  "table_caption_styles": ["QA1-表格编号"],
  "exclude_styles": ["toc 1", "toc 2"],
  "eln_number_regex": "NB\\d+-\\d+",
  "eln_keywords": ["电子实验记录本", "ELN", "electronic laboratory notebook"]
}
```

**各字段说明**：

| 字段 | 类型 | 说明 |
|------|------|------|
| `heading_pattern` | regex 字符串 | 匹配章节标题样式名的正则。不匹配的样式不会被当作章节 |
| `level_extraction` | regex 字符串 | 从样式名中提取层级数字的正则，**必须含一个捕获组**。算法取 `group(1)` 作为数字层级 |
| `body_styles` | 字符串数组 | 正文段落的样式名列表。ELN 声明只在这些样式的段落中查找 |
| `table_caption_styles` | 字符串数组 | 表格标题（编号）段落的样式名列表。算法从此样式段落提取 `table_number` 和 `title` |
| `exclude_styles` | 字符串数组 | 需要跳过的样式名列表（目录、页码等） |
| `eln_number_regex` | regex 字符串 | 匹配 ELN 编号的正则。编号会被提取并与其他条件组合判定 |
| `eln_keywords` | 字符串数组 | ELN 声明的关键词。段落需含至少一个关键词**且**匹配编号正则，才被认定为 ELN 声明。如果该文档编号可以独立判定，可为空数组 |

## 三、确定性算法阶段

算法收到配置后执行——**此阶段 LLM 不参与**。

### 阶段一：建立章节 → ELN 字典

1. **维护章节栈**：遍历每个段落，样式匹配 `heading_pattern` → 提取 `level_extraction` → 入栈（弹掉 ≥ 当前层级的旧节点）。栈从底到顶始终是 `L1 → L2 → L3 → ...`。
2. **跳过排除样式**：`exclude_styles` 中的样式直接跳过。
3. **识别 ELN 声明**：遍历每个非标题段落，样式在 `body_styles` 中 → 归一化文本 → 检查 `eln_keywords`（如果有）→ 匹配 `eln_number_regex` → 两个条件同时满足即认定为 ELN 声明。
4. **文本归一化**：统一连字符（en-dash/em-dash→普通减号）、全角括号转半角、压缩多余空格。
5. **归属规则**：声明段落的位置由栈当前状态决定。取当前栈的 **L2 标题** 和 **L3 标题** 组成 key `(L2, L3)`，将提取到的 ELN 编号挂到该 key 下（去重）。

### 阶段二：表格 → 章节 → ELN

1. **表格章节快照**：遍历文档元素，遇到表格时记录此刻章节栈的 `(L2, L3)`。
2. **表号解析优先级**：`table_number` 必须解析为报告正文中的真实表号，优先使用 caption 自带的 `Table N` 前缀；若 caption 不带编号，则用表目录（TOC）中的 `Table N 标题` 与 caption 标题顺序匹配。不得把 DOCX 物理表格顺序当作正文表号。
2. **两级分配规则**：

| 优先级 | 规则 | 条件 |
|--------|------|------|
| ① 直接命中 | 表格的 `(L2, L3)` 在阶段一字典中 | 多数实验章节 |
| ② L2 继承 | 取同一 L2 下所有子 L3 的 ELN 合并 | 工艺小结等无声明章节 |

## 四、CB1025 示例

CB1025 报告的 LLM 推理结果（`config.json`）：

```json
{
  "heading_pattern": "^QA1-\\d+级标题$",
  "level_extraction": "QA1-(\\d+)级标题",
  "body_styles": ["QA1-正文"],
  "table_caption_styles": ["QA1-表格编号"],
  "exclude_styles": ["toc 1", "toc 2"],
  "eln_number_regex": "NB\\d+-\\d+",
  "eln_keywords": ["电子实验记录本", "实验记录本", "ELN", "electronic laboratory notebook"]
}
```

用此配置运行 `eln_mapper.py`，产出 14 条章节→ELN 映射 + 92 张表的 ELN 归属，与手工维护的 mapping.json 完全一致。

**注意**：92 是 DOCX 物理表格数，不等于审查人看到的正文表号数量。输出给审查人的 `table_number` 必须始终以报告正文编号为准；未进入正文表号体系的物理表格可保留 `table_index`，但不得伪装为正文 `table_number`。

## 五、未知文档的自适应

如果遇到一份全新的报告模板：

1. LLM 观察样式分布，推理新的 `heading_pattern`（如 `^Heading \d+$`）、`body_styles`（如 `["Normal"]`）
2. ELN 编号正则保持 `NB\d+-\d+`（数据库格式稳定）
3. 如果新报告不使用关键词声明 ELN（如直接在表格脚注标注编号），配置 `eln_keywords` 为空数组，算法降级为"纯编号匹配 + 归属到最近 L3"
4. 如果 LLM 无法确定某些配置值，标记为 `"unknown"`，由人工补充后重新运行
