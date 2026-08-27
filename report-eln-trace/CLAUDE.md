# CB1025 报告-ELN 来源追溯与一致性校验 — 项目文档（v3）

> **Skill 名称**: `report-eln-trace`
> **版本**: v3
> **最后更新**: 2026-07-16

---

## 一、项目概述

对 CB1025 药品工艺开发报告进行 **ELN 来源追溯与客观信息一致性校验**。

核心逻辑：**报告中出现的客观信息 → 在可用数据源（ELN 正文 + 外部附件）中找到可证明的来源 → 数值/单位/参数一致性校验 → 无法确定的输出人工复核项**。

**不输出通过/不通过结论。AI 是证据核查助手，不是最终审核人。**

---

## 二、项目架构

```
.claude/skills/report-eln-trace/
│
├── SKILL.md                             # 主控制流程（Step 0→1→2→2.5→3 编排 + subagent 标准）
│
├── docs/
│   └── layer1-redesign.md               # ELN 结构化解析推理框架（Step 1 必读）
│
├── references/
│   ├── eln-mapping-guide.md             # ELN 映射解析逻辑指引（Step 0a 必读）
│   ├── trace-principles.md              # 来源追溯方法指南：原则 + 8维检查清单 + 案例（Step 2 必读）
│   ├── issue-types.md                   # 9 类问题定义与严重性分级（Step 2 必读）
│   ├── standardization-rules.md         # 噪音过滤规则：原则优先过滤（Step 2.5 必读）
│   ├── report-template.md               # 输出格式规范：Markdown 表头 + JSON schema（Step 3 必读）
│   └── how-to-read-report.md            # 差异报告阅读指南（面向审核人员）
│
└── scripts/
    ├── eln_mapper.py                    # ELN 映射生成（Step 0a）
    ├── extract_tables.py                # DOCX 表格提取入口（Step 0b）
    └── docx_table_parser.py             # DOCX OOXML 结构解析器
```

---

## 三、完整工作流

```
Step 0a: 生成 ELN 映射
  必读: eln-mapping-guide.md
  LLM 观察文档 → 推理配置 → eln_mapper.py → mapping.json

Step 0b: 提取报告表格
  extract_tables.py（读取 mapping.json）→ all_tables.json

Step 0b.5: 提取正文段落参数
  参考: body-text-tracing-guide.md
  python-docx 遍历段落 → 按子章节分段 → Agent 启发式识别参数（非固定分类）

Step 0c: ELN 数据源
  MCP 实时读取: mcp__eln-mcp__get_eln_experiment_content_raw(serial_no="NBxxxxx-xx", organ_code="#000001", include_raw=true)

Step 1: ELN 数据预处理
  必读: docs/layer1-redesign.md
  观察→判断粒度→规划→执行→验证（自适应推理，非固定规则）
  → 提取 labDocument 附件元信息（_FileName + _FileUrl，不下载）

Step 2: 执行来源追溯
  必读: trace-principles.md + issue-types.md + attachment-parsing-guide.md
  逐字段追溯。不做预筛选。全量输出 findings。
  → 正文未找到来源时：查附件注册表 → 按需下载附件 → 混合策略解析（.docx全文 / .pdf三层降级 / 其他格式自适应 / 视觉兜底）

Step 2.5: 复查过滤
  必读: standardization-rules.md
  核心过滤: SOURCE_FOUND + issue_type=null → 过滤（不展示）。附件来源+值一致同样适用此规则。
  原则优先过滤噪音（空格、限定符、分隔符等表达性差异）。
  SOURCE_MISSING/VALUE_MISMATCH/SOURCE_UNCERTAIN/PARSING_INSUFFICIENT 永不参与过滤。
  过滤仅影响 Markdown 展示，JSON 保留全量。

Step 3: 输出差异报告
  必读: report-template.md
  表头: | # | 表格 | 字段 | 报告值 | 来源值 | 说明 | 数据来源 | 严重性 |
  严重性仅 CRITICAL/HIGH/MEDIUM/LOW
  一行一字段，数值具体，数据来源具体，每行自包含
```

---

## 四、Subagent 并行策略

大报告按章节拆分为 subagent 并行追溯。核心原则：**subagent 与主 agent 执行相同质量的工作——完整走 Step 0→1→2→2.5→3 流程**。

- 每个 subagent 读取所有必读参考文档
- 禁止 subagent 再 spawn 子 agent 做追溯
- SKILL.md 定义了标准的 subagent prompt 模板
- 主 agent 汇总时执行格式归一化、去重、排序

---

## 五、严重性标准

| 严重性                   | 含义                                                              | 出现在报告中 |
| ------------------------ | ----------------------------------------------------------------- | :----------: |
| `CRITICAL`             | 数值严重偏差或工艺错误                                            |      ✅      |
| `HIGH`                 | 数据不一致或重要来源缺失                                          |      ✅      |
| `MEDIUM`               | 中等不一致                                                        |      ✅      |
| `LOW`                  | 命名/单位统一建议                                                 |      ✅      |
| `INFO`                 | 纯确认无误                                                        |  ❌ 不展示  |
| `PARSING_INSUFFICIENT` | 附件可下载但因编码限制无法自动提取（issue_type，非独立 severity） |      ✅      |

`MAJOR` 已废弃。`INFO` 仅在 JSON 中作为内部标记，不展示到报告。

---

## 六、已完成的工作

### 测试审计

| 报告                                       | 状态 | 备注                                                    |
| ------------------------------------------ | :--: | ------------------------------------------------------- |
| 第二轮测试报告（81表，第4章 T4-T84）       |  ✅  | 多轮迭代测试，验证所有 skill 功能                       |
| 原始报告_ORIGINAL_（81表，第4章 T4-T84） |  ✅  | 含 subagent 标准模板测试，零 MAJOR/INFO 残留            |
| ELN 映射引擎                               |  ✅  | 92/92 张表与手工 mapping.json 一致；端到端测试 4.4 通过 |

### 关键修复历程

| 修复            | 说明                                                                                         |
| --------------- | -------------------------------------------------------------------------------------------- |
| ELN 映射引擎    | LLM 观察文档 → 推理配置 → 确定性算法自动推导章节/表格 ELN 映射，消除外部 mapping.json 依赖 |
| 输入自包含      | 输入只需 DOCX 一份文件，不再依赖外部手工维护的映射文件                                       |
| 报告格式统一    | 删除旧逐 issue 格式，统一为汇总表格式                                                        |
| 输出噪音过滤    | 原则优先过滤替代模式匹配，消除空格/限定符/分隔符假阳性                                       |
| 严重性统一      | MAJOR→HIGH/MEDIUM，INFO 不展示                                                              |
| Subagent 标准化 | 模板 + 禁止嵌套，消除格式不一致                                                              |
| 文档去冗余      | trace-principles 合并 source-attribution + gold-cases，删除 whitelist-items                  |

---

## 七、已知限制

| 限制                                           | 状态                                                                                                                                                                                                                                                             |
| ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 正文段落参数追溯                               | 已实现（Step 0b.5 + body-text-tracing-guide.md）。Agent 启发式识别正文参数，与表格独立追溯，展示过滤与表格一致                                                                                                                                                   |
| PDF 附件中文 CMap 字体乱码                     | WPS 生成 PDF 时未写入 ToUnicode 映射（不可修复）。已通过混合策略（数值锚定 + 多模态视觉兜底）缓解，极端情况标记 PARSING_INSUFFICIENT。**⚠️ 强制规则：永远先跑 pdfplumber，禁止基于"中文可能乱码"的预判跳过解析。** 见 attachment-parsing-guide.md §五。 |
| 不同 agent 对复合值拆分粒度有差异              | 可接受范围内                                                                                                                                                                                                                                                     |
| layer1-redesign 为推理框架引导，非确定性解析器 | 符合设计意图                                                                                                                                                                                                                                                     |

## 八、表号口径约束

- `table_number` 的唯一合法含义是：**原报告正文中显示给审查人的表号**
- `docx_index` / `table_index` 仅是内部物理定位，不得出现在差异报告中替代表号
- 封面、审批、分发、培训等非正文物理表格不参与正文表号体系
- 若某个正文 caption 无法可靠解析到报告表号，应直接报错，禁止按物理顺序顺排
