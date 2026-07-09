"""core_algorithm/optw_scheduler.py — TTDP V2.0 认知与运筹学复合求解器

引入 Banister 体力模型、Sweller 认知负荷理论、Kahneman 展望理论与 Fogg 行为模型，
将调度器升级为拥有"心理学意识"和"行李软约束"的 AdvancedOPTWScheduler。
"""

from __future__ import annotations

import datetime
import math
from typing import Any, Dict, List, Optional


class AdvancedOPTWScheduler:
    def __init__(
        self,
        start_time: datetime.datetime,
        max_budget_hours: float,
        user_profile: Dict[str, Any],
    ) -> None:
        self.start_time = start_time
        self.current_time = start_time
        self.end_time_limit = start_time + datetime.timedelta(hours=max_budget_hours)

        # 1. Banister 体力槽 (Stamina)
        self.current_stamina: float = 100.0

        # 2. Sweller 认知负荷 (Cognitive Load)
        self.current_cognitive_load: float = 0.0

        # 3. Kahneman 损失厌恶系数 (Loss Aversion)
        self.lambda_loss: float = user_profile.get("loss_aversion", 2.25)

        # 4. 当前物理枷锁 (Luggage)
        self.luggage_count: int = user_profile.get("luggage_count", 0)

    def _prospect_theory_utility(self, cost_money: float, cost_stamina: float) -> float:
        """Kahneman 展望理论：计算主观痛感。"""
        pain_money = -self.lambda_loss * math.pow(cost_money, 0.88)
        pain_stamina = -self.lambda_loss * math.pow(cost_stamina, 0.88)
        return pain_money + pain_stamina

    def _calculate_fogg_probability(self, poi: Dict[str, Any], transit_mins: int) -> float:
        """Fogg 行为模型 B=MAP 整合判定。

        计算去该景点的综合"行动转化率 / 边际收益"。
        """
        # 【Motivation 动机】景点绝对质量
        motivation = poi.get("score", 5.0)

        # 【Ability 能力】剩余体力 + 认知余量 - 行李惩罚
        luggage_tolerance = poi.get("luggage_tolerance", 0.5)
        luggage_penalty = (self.luggage_count * 20) / luggage_tolerance

        ability_score = (
            (self.current_stamina * 0.6)
            + ((100 - self.current_cognitive_load) * 0.4)
            - luggage_penalty
        )
        if ability_score <= 0:
            return -999.0

        # 【Prompt 触发器】昼夜时间窗与环境阻尼
        time_decay = 1.0

        # 综合 Fogg 收益 = (M * A * P) / 痛感成本
        pain_cost = abs(
            self._prospect_theory_utility(
                cost_money=transit_mins * 1.5,
                cost_stamina=transit_mins * 2.0,
            )
        )
        return (motivation * math.log(ability_score + 1) * time_decay) / (pain_cost + 1)

    def solve_cognitive_itinerary(
        self,
        candidate_pois: List[Dict[str, Any]],
        start_location: str,
    ) -> List[Dict[str, Any]]:
        """认知觉醒版 OPTW 求解器主循环。

        候选 POI 需要新增字段：
        - luggage_tolerance (0.1~1.0)
        - is_rest_stop (bool)
        """
        unvisited = candidate_pois.copy()
        itinerary: List[Dict[str, Any]] = []
        current_loc = start_location

        while unvisited and self.current_time < self.end_time_limit:
            best_poi: Optional[Dict[str, Any]] = None
            best_fogg_yield = -float("inf")
            best_idx = -1
            best_arrival: Optional[datetime.datetime] = None
            best_leave: Optional[datetime.datetime] = None

            for idx, poi in enumerate(unvisited):
                # 1. 估算转移耗时 (后续由 TQEM 提供真实数据)
                transit_mins = 30 if current_loc != poi["name"] else 0
                arrival_t = self.current_time + datetime.timedelta(minutes=transit_mins)

                # 2. 营业时间硬窗判断 (Hard Constraint)
                # ── 脏数据清洗拦截器：防御 LLM/外部 API 返回的缺失或越界时间字段 ──
                _raw_open = (poi.get("open_time") or "").strip() or "00:00"
                _raw_close = (poi.get("close_time") or "").strip() or "23:59"
                # 修复国产 API / LLM 常见的 24:00 越界问题
                _raw_open = _raw_open.replace("24:00", "23:59")
                _raw_close = _raw_close.replace("24:00", "23:59")
                try:
                    open_t = datetime.datetime.strptime(_raw_open, "%H:%M").time()
                except ValueError:
                    open_t = datetime.time(0, 0)
                try:
                    close_t = datetime.datetime.strptime(_raw_close, "%H:%M").time()
                except ValueError:
                    close_t = datetime.time(23, 59)
                if arrival_t.time() > close_t:
                    continue

                if arrival_t.time() < open_t:
                    arrival_t = datetime.datetime.combine(arrival_t.date(), open_t)

                leave_t = arrival_t + datetime.timedelta(minutes=int(poi.get("duration_mins") or 90))
                if leave_t > self.end_time_limit:
                    continue

                # 3. 强制冷却机制 (Forced Cooldown)
                if (
                    self.current_cognitive_load > 80 or self.current_stamina < 30
                ) and not poi.get("is_rest_stop", False):
                    continue

                # 4. Fogg 行为模型计算时空收益
                fogg_yield = self._calculate_fogg_probability(poi, transit_mins)

                if fogg_yield > best_fogg_yield:
                    best_fogg_yield = fogg_yield
                    best_poi = poi
                    best_arrival = arrival_t
                    best_leave = leave_t
                    best_idx = idx

            if not best_poi:
                break

            # 5. 状态机推进与 Banister 代谢重算
            best_poi["scheduled_arrival"] = best_arrival.strftime("%H:%M")
            best_poi["scheduled_leave"] = best_leave.strftime("%H:%M")
            itinerary.append(best_poi)

            if best_poi.get("is_rest_stop", False):
                self.current_stamina = min(100.0, self.current_stamina + 40.0)
                self.current_cognitive_load = max(0.0, self.current_cognitive_load - 50.0)
            else:
                self.current_stamina = max(0.0, self.current_stamina - (best_poi["duration_mins"] * 0.3))
                self.current_cognitive_load += 15.0

            self.current_time = best_leave
            current_loc = best_poi["name"]
            unvisited.pop(best_idx)

        return itinerary