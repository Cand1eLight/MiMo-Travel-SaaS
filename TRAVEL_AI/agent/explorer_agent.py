"""agent/explorer_agent.py — Explorer Agent 联网海选引擎

全系统唯一允许调用联网搜索的节点。
负责将用户模糊意图转化为 OPTW 引擎所需的带时间窗和分数的结构化 POI 数组。
三层容错：联网搜索 -> LLM 提纯 -> 物理降级预案。
"""

from __future__ import annotations

import json
from typing import Any, Callable, Coroutine, Dict, List


class ExplorerAgent:
    def __init__(
        self,
        llm_client: Any,
        search_tool: Callable[[str], Coroutine[Any, Any, str]],
    ) -> None:
        """
        :param llm_client: 已初始化的 AsyncOpenAI 客户端
        :param search_tool: 异步联网搜索函数 (如小米 MiMo web search API 封装)
        """
        self.llm = llm_client
        self.search_tool = search_tool

    async def fetch_candidate_pois(
        self,
        city: str,
        user_preference: str,
    ) -> List[Dict[str, Any]]:
        """通过联网抓取最新数据，并提纯为 OPTW 结构化 JSON。"""

        # 1. 发动网络请求 (获取实时鲜活数据)
        search_query = f"{city} {user_preference} 必去景点 营业时间 最新情况"
        try:
            web_results = await self.search_tool(search_query)
        except Exception as e:
            print(f"[Explorer] 联网检索失败 ({e})，直接触发降级。")
            return self._fallback_pois(city)

        # 2. 强结构化提取 Prompt (切断幻觉，只提取 5-8 个)
        prompt = (
            "你是一个冷酷的数据清洗引擎。基于以下联网检索结果，提取 5-8 个高质量的兴趣点(POI)。\n\n"
            "【实时检索结果】:\n"
            f"{web_results}\n\n"
            "【严格输出格式】:\n"
            "必须输出合法的纯 JSON 数组，不要包含 ```json 标签，不要有任何多余文字。\n"
            "每个 POI 格式必须如下：\n"
            '{\n'
            '    "name": "景点名称",\n'
            '    "score": 浮点数 (1.0-10.0，基于热度),\n'
            '    "duration_mins": 整数 (建议游玩时间，如 120),\n'
            '    "open_time": "HH:MM" (24小时制，全天则为 "00:00"),\n'
            '    "close_time": "HH:MM" (24小时制，全天则为 "23:59")\n'
            '}\n'
        )

        # 3. LLM 提纯 (关闭 stream，确保拿到完整 JSON)
        try:
            resp = await self.llm.chat.completions.create(
                model="mimo-v2.5-pro",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
            )

            raw_content = resp.choices[0].message.content.strip()

            # 容错：强行剥离可能残存的 Markdown 块标签
            if raw_content.startswith("```"):
                raw_content = raw_content.split("\n", 1)[1]
                if raw_content.endswith("```"):
                    raw_content = raw_content.rsplit("\n", 1)[0]

            pois = json.loads(raw_content)
            return pois

        except Exception as e:
            print(f"[Explorer] LLM 数据清洗崩溃 ({e})，触发熔断降级。")
            return self._fallback_pois(city)

    def _fallback_pois(self, city: str) -> List[Dict[str, Any]]:
        """物理降级预案：当网络断开或 JSON 解析碎裂时，抛出经典安全底座。"""

        if "上海" in city:
            return [
                {"name": "外滩", "score": 9.5, "duration_mins": 60, "open_time": "00:00", "close_time": "23:59"},
                {"name": "上海博物馆东馆", "score": 9.0, "duration_mins": 180, "open_time": "10:00", "close_time": "18:00"},
                {"name": "武康大楼", "score": 8.5, "duration_mins": 45, "open_time": "00:00", "close_time": "23:59"},
                {"name": "豫园", "score": 8.8, "duration_mins": 120, "open_time": "09:00", "close_time": "16:30"},
            ]

        return []