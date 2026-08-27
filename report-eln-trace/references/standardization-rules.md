# 差异报告噪音过滤规则

> 本文档用于 Step 2 输出全量 findings 后、Step 3 生成 Markdown 报告**之前**的复查过滤。
> 过滤仅影响 Markdown 报告的展示，**JSON findings 保留全量记录**（含被过滤的项）。
>
> 本文档是引导框架，不是穷举清单。遇到未列出的模式时，基于过滤原则自主推理。

---

## 一、过滤目的

全量追溯会产生所有差异——包括大量"本质相同、仅表达不同"的噪音行。过滤层在展示前将它们识别并隐藏，让审核人员只看到需要关注的内容。

**安全原则**：宁可多展示一行噪音，不可隐藏一条真实问题。不确定时，不过滤。

---

## 二、过滤原则

面对一个 finding，判断：

> 报告值和 ELN 值的**物理含义**是否相同，仅**表达方式**不同？

- **是** → 过滤（不展示在 Markdown 报告中），JSON 中标记 `filtered: true`
- **否** → 保留展示
- **不确定** → 保留展示

---

## 三、已见过滤模式（示例，不穷举）

### 模式 1: 标准化后完全一致

```
finding: 报告="3 CV"  ELN="3CV"
判断: 去空白后均为 "3CV"，物理含义相同 → 过滤
```

```
finding: 报告="25.0 ~67.0 mg/mL"  ELN="25.0~67.0 mg/mL"
判断: 去除 ~ 两侧空格后一致，物理含义相同 → 过滤
```

```
finding: 报告="6F83773"  ELN="6F83773"
判断: 完全相同 → 过滤（这根本不应该被标记为 finding，追溯阶段就应是 SOURCE_FOUND 无 issue）
```

### 模式 2: 过程设计限定符

仅适用于表格标题含"工艺参数""小结""Summary""Parameter"等关键词的 finding：

```
finding: 报告=">=3 CV"  ELN="3CV"
判断: ">=" 是工艺规范补充，值与 ELN 精确值一致 → 过滤
```

```
finding: 报告=">=6 min"  ELN="6min"
判断: 同上，去限定符后一致 → 过滤
```

### 模式 3: 语义等价描述

```
finding: 报告="Breakthrough was collected 5mL/tube 20mAU~final"
         ELN="收峰参数20~20mAU，每管5.00mL"
判断: 不同语言描述同一操作，参数一致 → 过滤

注意: 仅适用于流程描述。材料名称/设备名称/数值参数不适用此模式。
```

### 模式 4: 设备简称 vs 全称（同一实体）

```
finding: 报告="高效液相色谱 | HPLC"  ELN="高效液相色谱仪"
判断: "色谱" vs "色谱仪" 是同一类设备的简称/全称，指向同一设备 → 过滤

finding: 报告="层析系统 | AKTA"  ELN="小试层析系统"
判断: "小试" 是 ELN 的设备使用场景标注，核心名称 "层析系统" 一致 → 过滤
```

---

## 四、不可过滤的模式（必须保留展示）

以下差异**绝对不可过滤**，必须保留在报告中：

- 数值不同（`pH7.2` vs `pH7.0`）
- 成分不同（含 NaCl vs 不含 NaCl）
- 单位不可换算（`mL` vs `g`）
- 来源缺失（`SOURCE_MISSING`）
- 来源不确定（`SOURCE_UNCERTAIN`）
- 材料/设备名称指向**不同实体**（`MabPurix A65` vs `MabSelect SuRe`）
- **任何不确定是否该过滤的情况**

---

## 五、过滤操作

对每个待输出的 finding，按以下流程决定：

```
1. finding 的 verdict 是 SOURCE_MISSING 或 SOURCE_UNCERTAIN？
     → 是 → 保留，不参与过滤

2. finding 的 issue_type 是 VALUE_MISMATCH？
     → 是 → 保留，不参与过滤

3. finding 的 issue_type 是 STANDARDIZATION_SUGGESTION 或 UNIT_NORMALIZATION_NOTICE？
     → 执行过滤判断（见下方）
```

### 过滤判断

对可过滤类型的 finding，按以下顺序判断——**原则在先，模式在次**：

```
Step A: 应用 §二 原则 — 报告值和 ELN 值的物理含义是否相同、仅表达方式不同？
     → 否 → 保留（本质性差异）
     → 不确定 → 保留（安全优先）

Step B: 辅助验证 — 这个差异是否可以套用 §三 中的某个已见模式？
     → 有匹配模式 → 增强过滤信心（但 Step A 的结论是前提）
     → 无匹配模式 → 不影响结论。只要 Step A 判定为表达性差异，即使不在模式列表中，仍应过滤

Step C: 排除检查 — §四 不可过滤清单中有无匹配？
     → 有 → 保留，无论如何不可过滤
     → 无 → 按 Step A 的结论执行
```

**关键**：Step A 的原则推理是决定性的。§三 的模式列表只是帮助 agent 识别已见过的表达性差异类型，不是必须匹配的白名单。即使差异不在 §三 的任何模式中，只要 Step A 判定为"物理含义相同、仅表达方式不同"，就应过滤。

### 示例

```
finding: 报告="pH7.0, 20 mM PB, 1 M NaCl"  ELN="pH7.0 20mM PB+1M NaCl"

Step A: 物理含义相同吗？pH=7.0、PB=20mM、NaCl=1M 全部一致。
        差异仅为逗号/加号/空格的书写习惯 → 相同 → 应过滤
Step B: 涉及逗号（模式2）、空格（模式1）、加号（无直接匹配但类似）
Step C: 不涉及数值/成分/单位差异 → 无不可过滤项
→ 过滤

---

## 六、过滤记录

被过滤的 finding 在 JSON 中增加：

```json
{
  "verdict": "SOURCE_FOUND",
  "issue_type": "STANDARDIZATION_SUGGESTION",
  "filtered": true,
  "filter_reason": "空白字符标准化后一致: '3 CV' vs '3CV'"
}
```

`filter_reason` 必须写具体原因，不得写"同上"或"噪音"。
