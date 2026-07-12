---
title: "MiMo Travel：把大模型旅行规划变成一条可执行的数据链路"
date: 2026-07-12 20:00:00
tags:
  - LLM
  - Agent
  - LangGraph
  - FastAPI
  - 运筹优化
  - MapLibre
categories:
  - 项目实践
  - 人工智能
cover: /img/mimo-travel-cover.png
description: "一次从自然语言、真实地图数据到可交互路线的旅行规划系统实践。"
---

> 本文是一篇工程架构复盘，面向了解 Python、HTTP API 和大语言模型基础概念的读者。文章中的代码和结论以项目当前代码为准，同时会明确标出尚处于架构设计阶段的部分。

![MiMo Travel 项目封面](https://204180371.xyz/PicGo/20260712230634262.png)

> 语言理解负责理解需求，外部 API 负责提供事实数据，运筹算法负责做可行性决策，前端负责把结果变成可交互的地图体验。

## 旅行规划不是文本生成问题

旅行规划最容易被低估的地方，是它看起来像一个聊天问题，实际上却是一个带有时间窗、空间距离和个人约束的决策问题。

用户说“带老人和行李，上午从虹口出发，想去几个景点，晚上六点前结束”，系统至少要处理这些事实：

- 景点是否真实存在，坐标是否可靠；
- 景点什么时候营业，需要停留多久；
- 相邻地点之间到底怎么走；
- 行李和同行人员会不会放大步行、换乘和等待的成本；
- 当前已经消耗了多少时间、体力和注意力；
- 这条路线能不能在现实中执行。

如果让大模型直接输出一篇攻略，它可以写出通顺的答案，却不能天然保证这些约束成立。

MiMo Travel 的做法是把问题拆开：

```text
大模型负责理解和编排
外部 API 负责提供事实数据
确定性算法负责排期和剪枝
前端负责把结果变成可交互地图
```

这也是这个项目最值得复盘的地方：它没有把“大模型更聪明”当作系统可靠性的唯一来源，而是把模型放回一个由数据、算法和协议共同组成的工程系统里。

## 本文的主要实现内容

- 用 LLM + Tool Calling 构建真实业务 Agent；
- 把外部 API 接入模型工作流；
- 让模型输出经过确定性算法校验；
- 为 Agent 设计流式前后端协议；
- 在地图产品中处理路线、GeoJSON 和坐标系转换；
- 需要区分“架构蓝图”和“当前已实现链路”。

## 项目当前的运行链路

项目分为 Python 后端和 Next.js 前端两部分：

```text
MiMo_Travel_SaaS/
├── TRAVEL_AI/              # FastAPI、Agent、工具和调度算法
├── travel-ai-frontend/     # Next.js 聊天界面与 MapLibre 地图
├── knowledge/              # 研究资料
└── AGENTS.md               # 多智能体 DAG 架构规范
```

当前真正运行的主链路主要集中在 `TRAVEL_AI/main.py` 和 `TRAVEL_AI/main_workflow.py`：

```mermaid
flowchart LR
    U[用户自然语言请求] --> API[FastAPI]
    API --> AG[LangGraph ReAct Agent]
    AG --> POI[tool_search_pois]
    POI --> AMAP1[高德 POI REST API]
    AMAP1 --> JSON[结构化 POI JSON]
    JSON --> PLAN[tool_calculate_itinerary]
    PLAN --> CPU[AdvancedOPTWScheduler]
    CPU --> IT[最终行程]
    IT --> ROUTE[高德路线 API]
    ROUTE --> LEG[路线 legs / polyline]
    LEG --> SSE[SSE]
    SSE --> CHAT[聊天界面]
    SSE --> MAP[MapLibre 地图]
```



图中最重要的关系是：LLM 并不直接生成坐标和路线。它通过工具拿到真实数据，再把算法处理过的结果解释给用户。

## 设计蓝图：用 DAG 给 Agent 划清职责

项目根目录的 `AGENTS.md` 定义了更完整的多节点架构：

```text
START → route_entry → profiler / editor
profiler → explorer → scheduler → interpreter → END
editor → END
```

每个节点都有自己的输入、输出和禁止事项：

| 节点 | 角色 | 负责什么 | 不负责什么 |
| --- | --- | --- | --- |
| `profiler` | Scanner | 提取行李、人数、时间窗等物理参数 | 不推荐景点，不寒暄 |
| `explorer` | Scraper | 获取并清洗真实 POI 数据 | 不规划先后顺序 |
| `scheduler` | CPU | 按时间窗和状态约束计算行程 | 不调用 LLM，不输出文本 |
| `editor` | Surgeon | 对既有行程做局部修改 | 不触发全局重算 |
| `interpreter` | Spokesperson | 解释最终排期和约束原因 | 不修改行程数据 |

这套设计的核心不是给节点起了几个漂亮的英文代号，而是建立了边界：

```text
能提取参数的节点，不应该擅自推荐景点。
能抓取数据的节点，不应该替用户决定顺序。
能计算路线的节点，不应该依赖模型的自由发挥。
能写解释的节点，不应该改动计算结果。
```

![MiMo Travel 多智能体 DAG 设计](https://204180371.xyz/PicGo/20260712231407218.png)

### 设计目标和当前实现不是一回事

需要诚实说明的是：这套 DAG 是项目的架构规范，但当前主入口已经演进为 LangGraph ReAct 工具链。

当前代码中已经存在并发挥作用的能力包括：

- `DualTrackProfiler`：物理约束和潜在状态提取；
- `ExplorerAgent`：联网搜索和 POI 结构化；
- `AdvancedOPTWScheduler`：确定性行程调度；
- `AcademicTransitOptimizer`：交通方式综合效用计算；
- SSE：状态、文本和地图数据的流式传输。

但 `editor`、`interpreter` 和 `route_entry` 尚未以完整独立节点的形式接入当前主入口。当前版本中，部分职责由 ReAct Agent 和最终模型输出共同承担。

这不是需要掩盖的差异。对于工程项目，设计蓝图和可运行实现本来就会随着迭代发生变化。把两者分开写清楚，反而能让架构演进更可信。

## Profiler：先检查约束，再决定是否规划

`DualTrackProfiler` 位于 `TRAVEL_AI/agent/profiler_agent.py`，它维护两类状态。

第一类是硬约束：

```python
self.hard_constraints = {
    "luggage_count": 0,
    "has_elderly_or_kids": False,
    "strict_time_limit": None,
}
```

第二类是潜在状态：

```python
self.latent_state = {
    "financial_capacity": {"mu": 0.5, "variance": 1.0},
    "stamina_willingness": {"mu": 0.5, "variance": 1.0},
    "cognitive_load": {"mu": 0.5, "variance": 1.0},
}
```

硬约束可以直接进入后续计算，潜在状态则通过方差判断是否已经收敛：

```python
def is_profile_converged(self) -> bool:
    for state in self.latent_state.values():
        if state["variance"] > self.confidence_threshold:
            return False
    return True
```

当关键信息没有收敛时，系统应该停下来追问，而不是把缺失参数交给调度器猜测。

```mermaid
flowchart TD
    A[用户输入] --> B[提取物理约束]
    B --> C{状态是否收敛}
    C -->|否| D[生成一句追问]
    C -->|是| E[导出调度参数]
    E --> F[进入 POI 搜索和行程计算]
```


在实际产品中，这种拦截机制比“马上给出一个看起来完整的答案”更重要。一个短追问的代价，通常小于一条现实中无法执行的路线。

## Explorer：把模糊偏好变成可计算的 POI

Explorer 的工作是把“我想逛博物馆和城市地标”变成调度器能够消费的结构化数组。

当前运行版本的 `tool_search_pois` 使用高德地图 REST API：

```python
@tool
async def tool_search_pois(city: str, preference: str) -> str:
    """Search real AMap POIs. Every item contains name, duration_mins, lng and lat."""
    if not AMAP_REST_KEY.strip():
        raise RuntimeError("AMAP_REST_KEY is missing; refusing mock POI data")
```

返回的数据至少需要包含：

```json
{
  "name": "上海博物馆",
  "score": 9.0,
  "duration_mins": 150,
  "open_time": "10:00",
  "close_time": "18:00",
  "lng": 121.49,
  "lat": 31.23
}
```

这里有一个明确的可靠性选择：没有 `AMAP_REST_KEY` 时，当前搜索工具拒绝生成伪造 POI 数据。

这会让系统在本地演示时更容易失败，但它避免了更隐蔽的问题：模型拿着虚构的坐标继续计算，最后地图和路线都看起来“像真的”。

Explorer 还处理了外部 API 的工程噪声：

- 使用 `asyncio.Lock` 控制搜索并发；
- 对高德限流进行重试；
- 过滤没有坐标的 POI；
- 补齐地址、类型和默认字段；
- 解析 POI 图片和网站信息；
- 空结果时显式抛出错误。


## Scheduler：真正决定“这一天能不能这样走”

项目的核心算法位于 `TRAVEL_AI/core_algorithm/optw_scheduler.py`。

`AdvancedOPTWScheduler` 并不是把 POI 按评分降序排列，而是在一个状态循环中不断评估候选点：

```text
当前时间、当前地点、当前体力、当前认知负荷
                 ↓
          枚举未访问 POI
                 ↓
       过滤时间窗和总预算时长
                 ↓
          计算综合收益
                 ↓
           选择当前最优点
                 ↓
      更新时间、体力、认知负荷
                 ↓
              下一轮
```

### 时间窗是硬约束

调度器首先估算抵达时间，再判断景点是否已经关闭：

```python
arrival_t = self.current_time + datetime.timedelta(minutes=transit_mins)

if arrival_t.time() > close_t:
    continue

if arrival_t.time() < open_t:
    arrival_t = datetime.datetime.combine(arrival_t.date(), open_t)
```

离开时间超过总行程上限的 POI 也会被剪掉：

```python
leave_t = arrival_t + datetime.timedelta(
    minutes=int(poi.get("duration_mins") or 90)
)

if leave_t > self.end_time_limit:
    continue
```

这一步把“景点值得去”变成了“景点现在去得成”。

![时间窗规划](https://204180371.xyz/PicGo/20260712231826026.png)

### 体力和认知负荷是动态状态

普通景点会消耗体力，并增加认知负荷：

```python
self.current_stamina = max(
    0.0,
    self.current_stamina - (best_poi["duration_mins"] * 0.3),
)
self.current_cognitive_load += 15.0
```

如果体力过低或认知负荷过高，系统会拒绝继续安排普通景点：

```python
if (
    self.current_cognitive_load > 80
    or self.current_stamina < 30
) and not poi.get("is_rest_stop", False):
    continue
```

休息点则可以恢复状态：

```python
if best_poi.get("is_rest_stop", False):
    self.current_stamina = min(100.0, self.current_stamina + 40.0)
    self.current_cognitive_load = max(
        0.0,
        self.current_cognitive_load - 50.0,
    )
```



### Fogg、展望理论和行李惩罚如何组合

候选 POI 的收益计算使用了一个启发式综合模型：

```python
ability_score = (
    (self.current_stamina * 0.6)
    + ((100 - self.current_cognitive_load) * 0.4)
    - luggage_penalty
)
```

景点评分作为动机，剩余体力和认知容量作为行动能力，交通时间和体力消耗则通过展望理论转换成成本：

```python
pain_money = -self.lambda_loss * math.pow(cost_money, 0.88)
pain_stamina = -self.lambda_loss * math.pow(cost_stamina, 0.88)
```

最终收益可以理解为：

```text
景点动机 × 当前行动能力
--------------------------------
交通、体力和换乘成本
```

这个模型不是在宣称“人的旅行体验可以被一个公式完整描述”。它的实际作用是提供一组稳定、可检查、可调参的决策规则，让系统不会只追逐景点评分。

## 从行程序列到真实道路

调度器输出的是有顺序的 POI 列表，地图需要的是相邻 POI 之间的道路路径。

后端在 `_build_legs` 中完成这个转换：

1. 取出相邻 POI；
2. 计算两点球面距离；
3. 依据距离选择交通方式；
4. 请求高德路线 API；
5. 解析 polyline；
6. 构造成前端消费的 `legs`。

当前版本使用的交通方式启发式规则是：

```python
mode = (
    "walking"
    if distance_km <= 1.5
    else "transit"
    if distance_km <= 8.0
    else "driving"
)
```

每一个路线段会携带：

```json
{
  "mode": "transit",
  "dense_path": [[121.49, 31.23], [121.50, 31.24]],
  "distance_m": 5200,
  "duration_min": 28.5,
  "cost_yuan": 4,
  "transit_lines": ["地铁2号线"],
  "from_name": "外滩",
  "to_name": "陆家嘴"
}
```

这里的职责分层很清楚：

- Scheduler 决定去哪几个点、顺序是什么；
- 高德路线 API 决定两个点之间实际怎么走；
- MapLibre 决定怎么画出来。

![行程序列到真实路线的转换](https://204180371.xyz/PicGo/20260712231521249.png)

## SSE：让模型、算法和地图同时有反馈

后端入口在 `TRAVEL_AI/main.py`，核心接口是：

```text
POST /api/v1/travel/plan
```

接口以 Server-Sent Events 返回四类事件：

```json
{"type": "status", "content": "正在搜索真实地点..."}
{"type": "chunk", "content": "路线已经生成"}
{"type": "map_data", "legs": []}
{"type": "done"}
```

前端根据事件类型分别处理：

| 事件 | 前端行为 |
| --- | --- |
| `status` | 追加状态日志 |
| `chunk` | 拼接 Markdown 文本 |
| `map_data` | 更新地图路线 |
| `error` | 展示错误信息 |
| `done` | 结束加载状态 |

```mermaid
sequenceDiagram
    participant U as 用户
    participant F as Next.js 前端
    participant B as FastAPI
    participant L as LLM Agent
    participant A as 高德 API
    participant S as Scheduler

    U->>F: 输入旅行需求
    F->>B: POST /api/v1/travel/plan
    B-->>F: status
    B->>L: 理解意图并选择工具
    L->>A: 搜索 POI
    A-->>L: 结构化 POI
    L->>S: calculate_itinerary
    S-->>L: 最终行程
    B->>A: 查询相邻路段
    A-->>B: polyline、距离、耗时
    B-->>F: map_data
    B-->>F: chunk
    B-->>F: done
```


流式传输解决了一个实际体验问题：POI 搜索、调度计算和路线查询都可能耗时。如果前端只能等待最终结果，用户会看到一段没有反馈的空白时间。

现在，状态、文本和地图可以按自己的节奏到达，前端也不需要知道后端每一步的内部实现。

## 前端：聊天是入口，地图才是结果的空间表达

前端位于 `travel-ai-frontend`，主要使用：

- Next.js 16；
- React 19；
- TypeScript；
- Tailwind CSS；
- React Markdown；
- MapLibre GL；
- `react-map-gl`；
- `gcoord`。

页面采用左右分栏：左侧是对话和状态日志，右侧是地图。

地图组件将 `legs` 转换成 GeoJSON：

```typescript
const routeData: FeatureCollection<LineString> = {
  type: "FeatureCollection",
  features: routeLegs.map((leg, index) => ({
    type: "Feature",
    id: `route-${index}`,
    properties: {
      mode: leg.mode,
      distance_m: leg.distance_m,
      duration_min: leg.duration_min,
      cost_yuan: leg.cost_yuan,
    },
    geometry: {
      type: "LineString",
      coordinates: legPoints(leg),
    },
  })),
};
```

路线颜色通过交通方式区分：

```text
步行：绿色
公共交通：蓝色
驾车：紫色
```

地图还提供了三个值得写进项目复盘的细节。

![真实路径时间规划](https://204180371.xyz/PicGo/20260712231921729.png)


### 坐标系转换

高德返回的是 GCJ-02 坐标，MapLibre 底图使用 WGS-84，因此前端通过 `gcoord` 转换：

```typescript
const [longitude, latitude] = gcoord.transform(
  point,
  gcoord.AMap,
  gcoord.WGS84,
);
```

没有这一步，路线可能会整体偏移，航点也可能无法和道路准确重合。

### 自动缩放到完整路线

收到路线数据后，地图会计算所有路线坐标的边界，并调用 `fitBounds`：

```typescript
map.fitBounds(bounds, {
  padding: 90,
  pitch: 60,
  bearing: -20,
  duration: 800,
  maxZoom: 15,
});
```

这让地图视野随着行程变化，而不是固定停留在初始城市视角。

### 航点和路线都可以点击

点击航点时，Popup 会显示：

- POI 名称；
- WGS-84 坐标；
- 地址和类型；
- 摘要；
- 官方网站；
- 百科资料；
- 图片。

点击路线时，Popup 会显示：

- 交通方式；
- 距离；
- 耗时；
- 费用；
- 公交或地铁线路。

![MiMo Travel 前端运行效果](https://204180371.xyz/PicGo/20260712231605017.png)

这一步让地图不再只是“结果截图”，而是一个可以继续追问和核对数据的界面。

## 为什么没有让模型直接生成一切

这个项目最重要的架构决策，也许是没有把所有工作都塞进 Prompt。

### 直接让 LLM 规划的方案

优点：

- 开发快；
- 交互自然；
- 对模糊表达有较强的适应能力。

缺点：

- 坐标、时间和路线容易出现幻觉；
- 结果难以复现；
- 很难保证营业时间约束；
- 不容易表达体力和行李等动态状态；
- 失败原因不容易定位。

### MiMo Travel 的混合方案

优点：

- 模型负责语言和工具编排；
- API 提供事实数据；
- 调度器负责可行性；
- 前端协议稳定；
- 每一层都可以独立调试。

代价：

- 代码量更多；
- 需要处理 API 限流和超时；
- 需要维护数据契约；
- 模型、工具和算法之间存在编排复杂度；
- 外部 API 不可用时，用户体验会变差。

这个取舍很明确：系统牺牲了一部分“马上生成答案”的简单性，换取了更强的可检查性。

## 当前版本的限制

### 1. 完整 DAG 尚未全部接入主流程

`profiler`、`explorer` 和 `scheduler` 已经有对应实现或实现思路，但 `editor` 和 `interpreter` 目前还没有作为独立节点完整运行。

当前版本应该描述为：

```text
LangGraph ReAct Agent
+ 真实 POI 工具
+ 确定性行程调度
+ 真实路线查询
+ SSE 和地图展示
```

而不是已经完成了全部 DAG 节点的生产级实现。

### 2. 当前路线方式选择是距离启发式

步行、公共交通和驾车的选择主要依据相邻 POI 的球面距离。它还没有把实时拥堵、天气、用户明确偏好和完整的多目标交通比较统一纳入一个全局求解器。

### 3. 调度器的初始坐标仍有改进空间

当前 `AdvancedOPTWScheduler` 的初始坐标是 `(0, 0)`，第一段距离并不是从真实出发地坐标开始计算。

后续应该把出发地先经过 geocoding 或 POI 搜索，再把真实坐标注入调度器。

### 4. 测试体系还不够完整

当前前端构建已经通过，但后端还需要补充：

- 调度器单元测试；
- 营业时间边界测试；
- 行李和疲劳状态测试；
- 高德 API mock 测试；
- SSE 帧解析测试；
- 前端地图点击和坐标转换测试。

这些测试会比继续堆 Prompt 更直接地提升系统可信度。

## FAQ：这个项目到底是不是多智能体

### 当前版本使用了多少个 Agent？

当前主入口使用 LangGraph ReAct Agent，通过工具完成 POI 搜索、行程计算和天气工具调用。Profiler、Explorer 等角色已经有独立模块或设计，但还没有全部以完整 DAG 节点方式接入主流程。

### 为什么 Scheduler 必须和 LLM 隔离？

因为营业时间、总时长、体力消耗和候选剪枝需要稳定、可复现的计算规则。让模型自由修改这些结果，会削弱系统的可测试性。

### 为什么要返回 `map_data`，只返回 Markdown 不行吗？

Markdown 适合解释，GeoJSON 和路线 legs 适合空间展示。拆成两种数据后，文本和地图可以独立更新，也方便未来接入其他客户端。

### Hexo Butterfly 能直接使用这篇文章吗？

可以。文章使用标准 Markdown、Mermaid 和图片路径占位。将图片放入 Hexo 的 `source/img/` 目录，并根据你的 Butterfly 配置调整图片路径即可。

## 下一步：从“能规划”走向“可持续编辑”

如果继续迭代，我会优先做四件事：

1. 把真实出发地坐标接入 Scheduler，修正第一段距离计算；
2. 为 `editor` 实现局部时间窗替换，避免用户修改一个景点时全局重算；
3. 将 `interpreter` 独立出来，只允许它解释已排入行程的数据；
4. 建立一组离线 fixture，覆盖时间窗、行李、体力和 API 失败场景。

这四项工作不依赖更大的模型，却会明显提高系统的工程完整度。

## 总结

MiMo Travel 的核心不是“用大模型生成旅游攻略”，而是尝试建立一条可检查的数据链路：

```text
自然语言
  → 用户约束
  → 真实 POI
  → 时间窗调度
  → 真实路线
  → SSE 事件
  → 可交互地图
```

大模型提供理解能力，外部 API 提供事实，算法提供约束，前端提供验证入口。

当这几部分被拆开之后，旅行规划就不再只是一次文本续写，而变成了一个可以调试、解释和继续演进的工程系统。

## 配图清单

建议至少准备下面 8 张图：

| 图片 | 建议文件名 | 用途 |
| --- | --- | --- |
| 文章首图 | `mimo-travel-cover.png` | 文章封面和 Butterfly 首页卡片 |
| 当前运行链路 | `mimo-travel-runtime-flow.png` | 解释后端、API、算法和前端关系 |
| 多智能体 DAG | `mimo-travel-dag.png` | 展示架构蓝图和节点边界 |
| Profiler 收敛 | `mimo-travel-profiler.png` | 展示追问和参数下发 |
| POI 数据管道 | `mimo-travel-poi-pipeline.png` | 展示 API 到标准 JSON 的清洗过程 |
| Scheduler 循环 | `mimo-travel-scheduler-loop.png` | 展示时间窗、体力和认知负荷 |
| 路线构建 | `mimo-travel-route-building.png` | 展示 itinerary 到 polyline 的转换 |
| 前端和 SSE | `mimo-travel-sse-sequence.png`、`mimo-travel-ui.png` | 展示实时交互和最终产品效果 |

如果暂时没有这些图片，可以先保留占位路径。文章的 Mermaid 图可以直接在 Hexo Butterfly 中渲染，运行截图和架构图则建议放到 `source/img/` 中。

## 参考代码位置

- FastAPI 与 SSE：`TRAVEL_AI/main.py`
- 当前 Agent 工作流：`TRAVEL_AI/main_workflow.py`
- Profiler：`TRAVEL_AI/agent/profiler_agent.py`
- Explorer：`TRAVEL_AI/agent/explorer_agent.py`
- 调度器：`TRAVEL_AI/core_algorithm/optw_scheduler.py`
- 交通效用模型：`TRAVEL_AI/transit_optimizer.py`
- 高德工具：`TRAVEL_AI/tools/amap_tools.py`
- 前端聊天：`travel-ai-frontend/app/page.tsx`
- 前端地图：`travel-ai-frontend/components/MapEngine.tsx`
