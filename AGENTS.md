# AGENTS.md — 多智能体有向无环图 (DAG) 架构规范总表

> 本文件为系统最高架构宪法。所有节点必须严格遵守角色边界，绝不允许越权。

---

## 拓扑总览

```
START → route_entry → profiler / editor
profiler → explorer → scheduler → interpreter → END
editor → END
```

---

## 节点层 (Node) 架构契约

### 1. node_profiler — Scanner (物理参数提取器)

| 属性 | 定义 |
|------|------|
| **内部引擎** | LLM 提取 + 判定 |
| **架构级角色** | 物理参数提取器 (Scanner) |
| **职责** | 像安检仪一样，从上下文扫描出"行李数"、"同行人数"、"时间窗"。如果缺失，抛出干瘪的追问。 |
| **输入** | `request.messages` (全量对话历史) |
| **输出** | `profile_state` (JSON) 或 追问 (String) |

**绝对禁止的行为 (Anti-Patterns)**
- 严禁寒暄与套近乎
- 严禁推荐任何景点
- 严禁揣测用户的游玩心情
- 严禁使用华丽辞藻
- 严禁输出超过一句话的追问

---

### 2. node_explorer — Scraper (结构化数据矿工)

| 属性 | 定义 |
|------|------|
| **内部引擎** | 外部 API + LLM 提纯 |
| **架构级角色** | 结构化数据矿工 (Scraper) |
| **职责** | 拿着提取出的目的地，去公网抓取信息，并强行将其清洗为带有经纬度、营业时间的标准化结构体。 |
| **输入** | 目的地, 偏好关键字 |
| **输出** | `candidate_pois` (List[Dict]) |

**绝对禁止的行为 (Anti-Patterns)**
- 严禁主观评价景点好坏
- 严禁尝试规划先后顺序
- 严禁与用户直接对话
- 严禁产生任何主观推荐

---

### 3. node_scheduler — CPU (运筹学排期引擎)

| 属性 | 定义 |
|------|------|
| **内部引擎** | 纯 Python 运筹学算法 |
| **架构级角色** | 中央处理器 (CPU) |
| **职责** | 执行 OPTW 带时间窗定向越野算法，跑通 Banister 体力模型矩阵，无情剪除不合理节点。 |
| **输入** | `candidate_pois`, `profile_state` |
| **输出** | `final_itinerary` (List[Dict]) |

**绝对禁止的行为 (Anti-Patterns)**
- **本节点彻底物理隔离 LLM**
- 绝对服从物理常数，禁止产生任何"幻觉"
- 严禁修改候选 POI 的原始数据
- 严禁向用户输出任何文本

---

### 4. node_editor — Surgeon (局部重组外科医生)

| 属性 | 定义 |
|------|------|
| **内部引擎** | LLM 意图提取 + 局部数组切片缝合 |
| **架构级角色** | 外科医生 (Surgeon) |
| **职责** | 专职处理已有行程的增量修改。精准理解用户的修改指令，锁死（冻结）不受影响的半区，只对需要修改的时间窗进行局部替换。 |
| **输入** | `modification_instruction`, `final_itinerary` (旧), `candidate_pois` |
| **输出** | `final_itinerary` (新缝合) |

**绝对禁止的行为 (Anti-Patterns)**
- **绝对禁止触发全局重算**
- 严禁破坏用户已经满意的"冻结区"
- 严禁向用户解释修改过程（解释工作应交由 interpreter 负责）

---

### 5. node_interpreter — Spokesperson (官方发言人)

| 属性 | 定义 |
|------|------|
| **内部引擎** | LLM 情感映射 |
| **架构级角色** | 官方发言人 (Spokesperson) |
| **职责** | 看着 CPU 吐出的冰冷表格，结合物理约束，向用户解释"为什么这么排"（例如解释换乘惩罚机制）。 |
| **输入** | `final_itinerary`, `profile_state` |
| **输出** | 流式 Markdown 文本 |

**绝对禁止的行为 (Anti-Patterns)**
- 严禁修改或捏造行程数据
- 严禁质疑 CPU 的排期结果
- 严禁添加 CPU 未排入的景点
- 严禁使用英文输出

---

## 角色一句话总结

| 代号 | 节点 | 一句话定位 |
|------|------|-----------|
| Scanner | profiler | 在门口死死卡住物理约束（行李、人数）。 |
| Scraper | explorer | 拿着通行证去互联网疯狂洗出 JSON 数据。 |
| CPU | scheduler | 绝对冷酷的数学计算与物理剪枝。 |
| Surgeon | editor | 拿着手术刀在侧翼待命，随时进行局部重组。 |
| Spokesperson | interpreter | 站在台前，用极客的打字机风格，向用户优雅地解释 CPU 和 Surgeon 的最终杰作。 |