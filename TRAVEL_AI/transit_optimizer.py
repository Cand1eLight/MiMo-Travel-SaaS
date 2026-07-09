"""transit_optimizer.py — 学术级 RUM-CPT 多目标非线性效用引擎

全面引入累积前景理论与随机效用最大化残差，用于交通方案量化评估。
支持基于用户动态上下文矩阵的权重注入，防止过拟合固定策略。
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, Optional


class AcademicTransitOptimizer:
    def __init__(
        self,
        expected_cost: float = 15.0,
        expected_walk: float = 1000.0,
        accumulated_steps: float = 0,
        user_profile: Optional[Dict[str, Any]] = None,
    ) -> None:
        if user_profile is None:
            user_profile = {}

        # 1. 动态经济敏感度
        budget_sensitivity = user_profile.get("budget_sensitivity", "normal")
        if budget_sensitivity == "tight":
            self.lambda_loss = 3.5
        elif budget_sensitivity == "loose":
            self.lambda_loss = 1.5
        else:
            self.lambda_loss = 2.25

        # 2. 动态体能上限
        fitness_level = user_profile.get("fitness_level", "average")
        if fitness_level == "athletic":
            base_limit = 8000.0
        elif fitness_level == "poor":
            base_limit = 3000.0
        else:
            base_limit = 5000.0

        status_multiplier = float(user_profile.get("status_multiplier", 1.0))
        self.max_physical_limit = base_limit * status_multiplier

        # CPT 基础参数
        self.alpha = 0.88
        self.beta = 0.88
        self.ref_cost = expected_cost
        self.ref_walk = expected_walk
        self.accumulated_walk = accumulated_steps

    def _prospect_value(self, actual: float, reference: float) -> float:
        diff = reference - actual
        if diff >= 0:
            return math.pow(diff, self.alpha)
        return -self.lambda_loss * math.pow(abs(diff), self.beta)

    def calculate_global_utility(
        self,
        duration_mins: float,
        cost: float,
        walking_dist: float,
        transfers: float,
        jam_prob: float = 0.0,
    ) -> float:
        money_utility = self._prospect_value(cost, self.ref_cost)
        time_penalty = -1.5 * duration_mins

        total_walk = self.accumulated_walk + walking_dist
        if total_walk > self.max_physical_limit:
            physical_decay = -math.exp(4 * (total_walk / self.max_physical_limit)) * 10
        else:
            physical_decay = self._prospect_value(walking_dist, self.ref_walk)

        cognitive_load = -math.pow(transfers, 2) * 5.0

        if jam_prob > 0:
            delta = 0.65
            jam_delta = math.pow(jam_prob, delta)
            one_minus_delta = math.pow(1 - jam_prob, delta)
            distorted_prob = jam_delta / math.pow(jam_delta + one_minus_delta, 1 / delta)
            risk_penalty = -distorted_prob * (duration_mins * 2.0)
        else:
            risk_penalty = 0.0

        epsilon = random.uniform(-2.0, 2.0)

        total_utility = money_utility + time_penalty + physical_decay + cognitive_load + risk_penalty + epsilon
        return round(total_utility, 2)