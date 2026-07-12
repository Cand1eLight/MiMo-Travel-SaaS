# MiMo Travel: Multimodal Multi-Agent Planning SaaS

![MiMo Travel Readme Banner](https://204180371.xyz/PicGo/20260712234154918.png)

MiMo Travel is a multimodal multi-agent travel planning SaaS for real-world trips. It accepts natural-language requests, retrieves real POI and routing data, applies time-window itinerary scheduling, and presents the result through a streaming chat interface and an interactive 3D map.

The project is not just an LLM that writes a plausible travel guide. It connects the following pipeline:

```text
Natural-language request
    -> constraint extraction
    -> real POI search
    -> time-window scheduling
    -> real route calculation
    -> SSE streaming
    -> chat explanation + interactive map
```

> The current main flow includes LangGraph ReAct, real AMap POI and route queries, deterministic itinerary scheduling, SSE, and a MapLibre map. The independent `editor` and `interpreter` nodes are part of the planned architecture and are still being integrated.

## Project Overview

A user can submit a request such as:

> I am in Shanghai. Visit the Bund first, then Lujiazui. I have luggage and need to finish before 6 PM.

The system attempts to:

- Understand the origin, destinations, preferences, and time constraints.
- Retrieve real place names, coordinates, addresses, and POI metadata.
- Remove candidates that violate opening hours or the total time budget.
- Select walking, public transit, or driving based on distance.
- Account for luggage, stamina, cognitive load, and transfer costs.
- Stream itinerary text and map routes to the frontend.

## Key Features

### 1. LangGraph ReAct Tool Orchestration

The current main workflow uses a `LangGraph ReAct Agent` as the orchestration layer. It calls POI search and itinerary calculation tools through function calling.

The model handles language understanding, tool selection, and explanation. Coordinates, routes, and itinerary ordering come from real APIs and deterministic algorithms rather than unconstrained model output.

### 2. Real Map Data and Coordinate Conversion

The backend uses AMap REST APIs to retrieve:

- Standard POI names;
- Addresses and administrative areas;
- Longitude and latitude;
- Road-level route polylines;
- Distance, duration, and cost;
- Bus and metro line information.

AMap returns GCJ-02 coordinates while the MapLibre basemap uses WGS-84. The frontend uses `gcoord` to convert coordinates before rendering, preventing route and waypoint offsets.

### 3. Multimodal Optimization and Time-Window Scheduling

`AdvancedOPTWScheduler` evaluates candidate POIs under time-window and state constraints, including:

- Opening hours;
- Expected visit duration;
- Total itinerary budget;
- Current stamina;
- Cognitive load;
- Luggage penalties;
- POI scores and transportation cost.

Adjacent locations are assigned walking, public transit, or driving routes according to distance, then resolved through the AMap routing API.

### 4. SSE Streaming for Text and Map Rendering

The backend uses Server-Sent Events to stream status updates, model text, and structured map data:

```json
{"type": "status", "content": "Searching for real places..."}
{"type": "chunk", "content": "The itinerary is ready"}
{"type": "map_data", "legs": []}
{"type": "done"}
```

The frontend handles each event independently:

- `status`: show the current Agent stage;
- `chunk`: append streamed Markdown text;
- `map_data`: update routes and waypoints;
- `error`: display backend failures;
- `done`: finish the current request.

### 5. MapLibre 3D Situation Map

The frontend uses React, MapLibre GL, and GeoJSON to render an interactive map with:

- 3D building extrusions;
- Different route colors for walking, transit, and driving;
- Glow and primary route layers;
- Automatic viewport fitting for the complete itinerary;
- Clickable route segments with distance, duration, cost, and line details;
- Clickable waypoints with POI address, type, summary, images, and reference links;
- Light and dark themes.

## Agent Architecture

The project defines a role-separated multi-agent DAG:

```text
START -> route_entry -> profiler / editor
profiler -> explorer -> scheduler -> interpreter -> END
editor -> END
```

| Node | Role | Responsibility | Forbidden behavior |
| :--- | :--- | :--- | :--- |
| `profiler` | Scanner | Extract luggage, group size, and time-window constraints | Must not recommend attractions or make small talk |
| `explorer` | Scraper | Retrieve and normalize real POI data | Must not plan the visit order |
| `scheduler` | CPU | Calculate the itinerary under time and state constraints | Must not call an LLM for free-form decisions |
| `editor` | Surgeon | Apply local changes to an existing itinerary | Must not trigger a global recomputation |
| `interpreter` | Spokesperson | Explain the final schedule and its constraints | Must not modify calculated itinerary data |

This separation keeps creative language interaction in the model layer while keeping critical calculations inspectable and reproducible.

The currently executable main path is:

```text
FastAPI
  -> LangGraph ReAct Agent
  -> tool_search_pois
  -> tool_calculate_itinerary
  -> AdvancedOPTWScheduler
  -> AMap routing API
  -> SSE
  -> Chat UI + MapLibre map
```

## System Architecture

```mermaid
flowchart LR
    U[User request] --> API[FastAPI]
    API --> AG[LangGraph ReAct Agent]
    AG --> POI[POI Search Tool]
    POI --> AMAP1[AMap POI REST API]
    AMAP1 --> DATA[Structured POI JSON]
    DATA --> PLAN[Itinerary Tool]
    PLAN --> CPU[AdvancedOPTWScheduler]
    CPU --> IT[Final itinerary]
    IT --> ROUTE[AMap routing API]
    ROUTE --> GEO[GeoJSON / Polyline]
    GEO --> SSE[SSE]
    SSE --> CHAT[React Chat UI]
    SSE --> MAP[MapLibre 3D Map]
```

## Technology Stack

### Backend

- Python
- FastAPI
- LangChain / LangGraph
- MiMo LLM API
- httpx
- Pydantic
- Server-Sent Events (SSE)

### Algorithms and Data

- OPTW: Orienteering Problem with Time Windows
- `AdvancedOPTWScheduler` for candidate selection and constraint pruning
- Banister-inspired stamina modeling
- Sweller-inspired cognitive-load modeling
- Kahneman prospect-theory loss aversion
- Fogg-inspired heuristic scoring
- AMap POI, walking, driving, and transit APIs
- GeoJSON and route polylines

### Frontend

- Next.js 16
- React 19
- TypeScript
- Tailwind CSS
- MapLibre GL
- `react-map-gl`
- React Markdown
- `gcoord`
- Lucide React

## Project Structure

```text
MiMo_Travel_SaaS/
├── AGENTS.md                         # Multi-agent DAG specification
├── README.md                         # Chinese project documentation
├── README.en.md                      # English project documentation
├── mimo-travel-architecture.md       # Technical blog draft
├── TRAVEL_AI/                        # Python backend
│   ├── main.py                       # FastAPI entrypoint and SSE response
│   ├── main_workflow.py              # Current ReAct workflow
│   ├── agent/
│   │   ├── profiler_agent.py         # Physical constraint extraction
│   │   ├── explorer_agent.py         # POI search and normalization design
│   │   └── travel_llm.py             # Legacy Supervisor workflow
│   ├── core_algorithm/
│   │   └── optw_scheduler.py         # Itinerary scheduler
│   ├── tools/
│   │   ├── amap_tools.py             # AMap tools
│   │   └── schemas.py                # Tool Calling schemas
│   ├── transit_optimizer.py          # Transportation utility scoring
│   └── api/schemas.py                # Request models
└── travel-ai-frontend/               # Next.js frontend
    ├── app/page.tsx                  # Chat UI and SSE consumer
    └── components/MapEngine.tsx      # MapLibre map component
```

## Getting Started

### Configure the backend

```bash
cd TRAVEL_AI
```

Create or edit `.env`:

```dotenv
AMAP_WEB_KEY=your_amap_web_key
AMAP_REST_KEY=your_amap_rest_key
MIMO_API_KEY=your_mimo_api_key
MIMO_BASE_URL=https://api.xiaomimimo.com/v1
```

Install the Python dependencies, then start FastAPI:

```bash
uvicorn main:app --reload --port 8000
```

API endpoint:

```text
POST http://localhost:8000/api/v1/travel/plan
```

Example request:

```json
{
  "user_query": "Plan a museum and city-landmark route from Hongkou, Shanghai, and finish before 6 PM"
}
```

### Start the frontend

```bash
cd travel-ai-frontend
npm install
npm run dev
```

Open `http://localhost:3000` in a browser.

The frontend defaults to:

```text
http://localhost:8000/api/v1/travel/plan
```

If the backend runs elsewhere, update the request URL in `travel-ai-frontend/app/page.tsx`.

## Current Status

### Implemented

- FastAPI planning endpoint;
- LangGraph ReAct Agent;
- AMap POI search;
- Time-window itinerary scheduling;
- Walking, public transit, and driving route queries;
- SSE streaming for text and map data;
- Next.js and MapLibre map interface;
- Interactive POI and route details;
- GCJ-02 to WGS-84 frontend coordinate conversion.

### In Progress

- Integrate `editor` for local edits to an existing itinerary;
- Split `interpreter` into an independent result-explanation node;
- Initialize the scheduler with the real origin coordinate;
- Add scheduler, API mock, SSE, and map interaction tests;
- Improve multi-objective transportation optimization;
- Connect the complete DAG route entry to the current main workflow.

## Verification

Build the frontend for production:

```bash
cd travel-ai-frontend
npm run build
```

The frontend production build has been verified. Full backend integration requires Python dependencies and valid API keys.

## Related Links

- **Technical architecture blog**: [Read the Hexo article](https://cand1elight.github.io/)
- **Chinese documentation**: [`README.md`](README.md)
- **Architecture specification**: [`AGENTS.md`](AGENTS.md)
- **Frontend documentation**: [`travel-ai-frontend/README.md`](travel-ai-frontend/README.md)

## License

This project does not currently specify an open-source license. Add an appropriate `LICENSE` file before public release.

---

> This project showcases a practical approach to multi-agent orchestration, deterministic itinerary scheduling, real-world map API integration, streaming UX, and full-stack engineering.
