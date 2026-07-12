# MiMo Travel: Multimodal Multi-Agent Planning SaaS

![MiMo Travel Readme Banner](https://204180371.xyz/PicGo/20260712234154918.png)

[中文](#mimo-travel-多模态多智能体旅行规划-saas) | [English](#english)

## MiMo Travel: 多模态多智能体旅行规划 SaaS

MiMo Travel 是一套面向真实出行场景的多智能体旅行规划系统。它接收用户的自然语言请求，搜索真实 POI 和路线数据，结合带时间窗的行程调度算法，生成可以落到真实道路上的旅行路线，并通过聊天界面和交互式 3D 地图同步展示结果。

它解决的不是“让大模型写一篇旅游攻略”，而是把以下链路连接起来：

```text
自然语言需求
    -> 用户约束提取
    -> 真实 POI 搜索
    -> 时间窗与状态调度
    -> 真实路线查询
    -> SSE 流式传输
    -> 聊天解释 + 交互式地图
```

> 项目当前主流程已经实现了 LangGraph ReAct、真实高德 POI/路线查询、确定性行程调度、SSE 和 MapLibre 地图。`editor`、`interpreter` 等独立节点属于既定架构中的持续演进部分，详见 [当前状态](#当前状态)。

## 🎯 Project Overview | 项目概览

用户可以用自然语言提出类似下面的需求：

> 我在上海，先去外滩，再去陆家嘴，带着行李，希望六点前结束。

系统会尝试完成以下工作：

- 理解出发地、目的地、偏好和时间限制；
- 获取真实地点的名称、经纬度和基础信息；
- 过滤不满足营业时间或总时长约束的候选 POI；
- 根据距离选择步行、公共交通或驾车路线；
- 考虑行李、体力、认知负荷和换乘代价；
- 将行程文本和地图路线实时推送到前端。

## 🚀 Key Features | 项目核心亮点

### 1. LangGraph ReAct 强约束工具编排

项目使用 `LangGraph ReAct Agent` 作为当前主流程的编排中枢，通过 Tool Calling 调用 POI 搜索和行程计算工具。

模型负责理解自然语言、选择工具和解释结果，但经纬度、路线和行程顺序来自真实 API 与确定性算法，而不是由模型自由编造。

### 2. 真实地图数据与坐标系校正

后端通过高德地图 REST API 获取真实 POI 和路线数据，包括：

- 标准 POI 名称；
- 地址和行政区；
- 经纬度；
- 真实道路 Polyline；
- 距离、耗时和费用；
- 公交或地铁线路。

高德地图返回的坐标使用 GCJ-02，MapLibre 底图使用 WGS-84。前端通过 `gcoord` 完成坐标转换，避免路线和航点在地图上出现整体偏移。

### 3. 多模态运筹与时间窗调度

`AdvancedOPTWScheduler` 将候选 POI 放入带时间窗的调度过程，综合考虑：

- 景点营业时间；
- 预计游玩时长；
- 总行程预算时间；
- 当前体力；
- 当前认知负荷；
- 携带行李造成的惩罚；
- 景点评分与交通成本。

相邻地点之间的路线会根据距离选择步行、公共交通或驾车，并通过高德路线 API 获取真实道路轨迹。

### 4. SSE 流式双端渲染

后端使用 Server-Sent Events 同时传输状态、模型文本和结构化地图数据：

```json
{"type": "status", "content": "正在搜索真实地点..."}
{"type": "chunk", "content": "路线已经生成"}
{"type": "map_data", "legs": []}
{"type": "done"}
```

前端可以分别处理这些事件：

- `status`：展示 Agent 当前阶段；
- `chunk`：逐步渲染 Markdown 文本；
- `map_data`：更新地图路线和航点；
- `error`：展示后端异常；
- `done`：结束当前请求。

### 5. MapLibre 3D 态势感知地图

前端基于 React、MapLibre GL 和 GeoJSON 构建交互式地图：

- 3D 建筑拉伸图层；
- 步行、公共交通和驾车路线使用不同颜色；
- 路线带有发光层和主线层；
- 地图自动缩放到完整行程范围；
- 点击路线查看距离、耗时、费用和线路；
- 点击航点查看 POI 地址、类型、摘要、图片和参考链接；
- 支持明暗主题切换。

## 🧠 Agent Architecture | 智能体架构

项目设计了一套职责边界清晰的多智能体 DAG：

```text
START -> route_entry -> profiler / editor
profiler -> explorer -> scheduler -> interpreter -> END
editor -> END
```

| 节点 | 角色 | 负责事项 | 禁止事项 |
| :--- | :--- | :--- | :--- |
| `profiler` | Scanner | 提取行李、人数、时间窗等物理参数 | 禁止推荐景点，禁止寒暄 |
| `explorer` | Scraper | 获取并清洗真实 POI 数据 | 禁止规划先后顺序 |
| `scheduler` | CPU | 按时间窗和状态约束计算行程 | 禁止调用大模型自由发挥 |
| `editor` | Surgeon | 对既有行程做局部修改 | 禁止触发全局重算 |
| `interpreter` | Spokesperson | 解释最终排期和约束原因 | 禁止修改计算结果 |

这套设计把“理解、取数、计算、编辑和解释”拆成不同职责，目标是让模型的创造性集中在语言交互上，让关键计算保持可检查和可复现。

当前可运行主流程主要是：

```text
FastAPI
  -> LangGraph ReAct Agent
  -> tool_search_pois
  -> tool_calculate_itinerary
  -> AdvancedOPTWScheduler
  -> 高德路线 API
  -> SSE
  -> 聊天界面 + MapLibre 地图
```

## 🏗️ System Architecture | 系统架构

```mermaid
flowchart LR
    U[用户自然语言请求] --> API[FastAPI]
    API --> AG[LangGraph ReAct Agent]
    AG --> POI[POI Search Tool]
    POI --> AMAP1[高德 POI REST API]
    AMAP1 --> DATA[结构化 POI JSON]
    DATA --> PLAN[Itinerary Tool]
    PLAN --> CPU[AdvancedOPTWScheduler]
    CPU --> IT[最终行程]
    IT --> ROUTE[高德路线 API]
    ROUTE --> GEO[GeoJSON / Polyline]
    GEO --> SSE[SSE]
    SSE --> CHAT[React Chat UI]
    SSE --> MAP[MapLibre 3D Map]
```

## 🛠️ Technology Stack | 技术栈

### Backend | 后端

- Python
- FastAPI
- LangChain / LangGraph
- MiMo LLM API
- httpx
- Pydantic
- Server-Sent Events（SSE）

### Algorithm and Data | 算法与数据

- OPTW：带时间窗的定向越野问题
- AdvancedOPTWScheduler：行程候选点调度与约束剪枝
- Banister：体力状态建模
- Sweller：认知负荷建模
- Kahneman：展望理论中的损失厌恶
- Fogg：行为模型启发式评分
- 高德 POI REST API
- 高德步行、驾车和公共交通路线 API
- GeoJSON / Polyline

### Frontend | 前端

- Next.js 16
- React 19
- TypeScript
- Tailwind CSS
- MapLibre GL
- react-map-gl
- React Markdown
- gcoord
- Lucide React

## 📁 Project Structure | 项目结构

```text
MiMo_Travel_SaaS/
├── AGENTS.md                         # 多智能体 DAG 架构规范
├── README.md                         # 项目说明
├── mimo-travel-architecture.md       # 项目技术博客草稿
├── TRAVEL_AI/                        # Python 后端
│   ├── main.py                        # FastAPI 入口与 SSE 响应
│   ├── main_workflow.py               # 当前 ReAct 工作流
│   ├── agent/
│   │   ├── profiler_agent.py          # 物理约束提取
│   │   ├── explorer_agent.py          # POI 搜索与结构化设计
│   │   └── travel_llm.py              # 旧版 Supervisor 工作流
│   ├── core_algorithm/
│   │   └── optw_scheduler.py          # 行程调度算法
│   ├── tools/
│   │   ├── amap_tools.py              # 高德地图工具
│   │   └── schemas.py                 # Tool Calling Schema
│   ├── transit_optimizer.py            # 交通综合效用计算
│   └── api/schemas.py                  # 请求数据模型
└── travel-ai-frontend/                # Next.js 前端
    ├── app/page.tsx                    # 聊天界面和 SSE 消费
    └── components/MapEngine.tsx        # MapLibre 地图组件
```

## 🚀 Getting Started | 本地运行

### 1. 配置后端环境

进入后端目录：

```bash
cd TRAVEL_AI
```

创建或编辑 `.env`：

```dotenv
AMAP_WEB_KEY=your_amap_web_key
AMAP_REST_KEY=your_amap_rest_key
MIMO_API_KEY=your_mimo_api_key
MIMO_BASE_URL=https://api.xiaomimimo.com/v1
```

其中：

- `AMAP_WEB_KEY`：启动时的高德 Web 服务 Key 校验；
- `AMAP_REST_KEY`：POI 搜索和后端真实路线查询；
- `MIMO_API_KEY`：MiMo 模型接口认证；
- `MIMO_BASE_URL`：MiMo API 服务地址。

安装 Python 依赖后启动：

```bash
uvicorn main:app --reload --port 8000
```

API 地址：

```text
POST http://localhost:8000/api/v1/travel/plan
```

请求示例：

```json
{
  "user_query": "从上海虹口出发，安排一天的博物馆和城市地标路线，晚上六点前结束"
}
```

### 2. 启动前端

```bash
cd travel-ai-frontend
npm install
npm run dev
```

打开：

```text
http://localhost:3000
```

前端默认请求：

```text
http://localhost:8000/api/v1/travel/plan
```

如果后端地址不同，请修改 `travel-ai-frontend/app/page.tsx` 中的请求地址。

## ✅ Current Status | 当前状态

### 已完成

- FastAPI 规划接口；
- LangGraph ReAct Agent；
- 高德 POI 搜索；
- 带时间窗的行程调度；
- 步行、公共交通和驾车路线查询；
- SSE 流式文本和地图数据；
- Next.js + MapLibre 地图界面；
- POI 和路线交互信息展示；
- GCJ-02 到 WGS-84 的前端坐标转换。

### 持续演进

- 将 `editor` 接入既有行程的局部修改流程；
- 将 `interpreter` 拆分为独立的结果解释节点；
- 使用真实出发地坐标初始化调度器；
- 增加调度器、API Mock、SSE 和地图交互测试；
- 完善交通方式的多目标全局优化；
- 将完整 DAG 路由入口接入当前主流程。

## 🧪 Verification | 验证

前端生产构建：

```bash
cd travel-ai-frontend
npm run build
```

当前前端构建已验证通过。后端需要在安装 Python 依赖并配置有效 API Key 后进行完整联调。

## 📖 Related Links | 相关链接

- **项目技术架构博客**：[查看 Hexo 技术文章](https://cand1elight.github.io/)
- **架构规范**：[`AGENTS.md`](AGENTS.md)
- **前端项目说明**：[`travel-ai-frontend/README.md`](travel-ai-frontend/README.md)



## 📄 License

当前项目尚未指定开源许可证。如需公开发布，请先补充合适的 License 文件。

---
