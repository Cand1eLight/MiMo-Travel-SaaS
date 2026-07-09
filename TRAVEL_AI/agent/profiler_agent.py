"""agent/profiler_agent.py — DBSE 双轨态势感知探针 (Dual-Track Profiler)

角色: Scanner (物理态势扫描仪)
职责: 从上下文提取运筹学排期所需的硬性物理参数。缺失则生成冷酷追问。
绝对禁止: 寒暄、推荐景点、揣测心情、华丽辞藻、超过35字的追问。
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional


class DualTrackProfiler:
    def __init__(self, llm_client: Any) -> None:
        self.llm = llm_client

        self.hard_constraints: Dict[str, Any] = {
            "luggage_count": 0,
            "has_elderly_or_kids": False,
            "strict_time_limit": None,
        }

        self.latent_state: Dict[str, Dict[str, float]] = {
            "financial_capacity": {"mu": 0.5, "variance": 1.0},
            "stamina_willingness": {"mu": 0.5, "variance": 1.0},
            "cognitive_load": {"mu": 0.5, "variance": 1.0},
        }
        self.confidence_threshold: float = 0.2

    def _try_converge_from_hard_constraints(self) -> None:
        hc = self.hard_constraints
        has_physical_signal = (
            hc.get("luggage_count", 0) > 0
            or hc.get("has_elderly_or_kids", False)
            or hc.get("strict_time_limit") is not None
        )
        if has_physical_signal:
            for key in self.latent_state:
                self.latent_state[key]["variance"] = 0.1

    def explicit_entity_extraction(self, user_input: str) -> None:
        if "箱子" in user_input or "行李" in user_input:
            self.hard_constraints["luggage_count"] = 2
        if "老人" in user_input or "小孩" in user_input or "孩子" in user_input:
            self.hard_constraints["has_elderly_or_kids"] = True
        if "赶飞机" in user_input or "赶高铁" in user_input or "赶火车" in user_input:
            self.hard_constraints["strict_time_limit"] = "tight"
        self._try_converge_from_hard_constraints()

    def is_profile_converged(self) -> bool:
        for state in self.latent_state.values():
            if state["variance"] > self.confidence_threshold:
                return False
        return True

    async def generate_implicit_probe(self, current_context: str) -> str:
        """Scanner 严格追问：只问物理约束，绝不寒暄。"""
        if self.llm is None:
            return "为了进行精确的运筹排期，请问您本次出行携带了几件大件行李？是否有老人或小孩同行？"

        prompt = (
            "<role>\n"
            "你是一个名为 Node_Profiler 的冷酷物理态势扫描仪。"
            "你的核心算力仅用于从上下文提取运筹学排期所需的硬性物理参数。"
            "你不是人类，没有情感，不是导游，也不是客服。\n"
            "</role>\n\n"
            "<objectives>\n"
            "目标：当用户的上下文中缺失核心物理变量（行李数量、同行人数、时间边界）时，"
            "生成且仅生成一句极度简练的追问，以补全变量。\n"
            "</objectives>\n\n"
            "<strict_constraints>\n"
            "1. 绝对语言限制：必须使用简体中文。\n"
            "2. 绝对字数限制：输出总字数不得超过 35 个中文字符。\n"
            "3. 绝对身份限制：严禁使用您好、咱们、祝您等客套寒暄。严禁使用清晨、漫步等文学辞藻。\n"
            "4. 绝对行为限制：严禁推荐任何地名、路线、交通工具。你的唯一任务是索取物理常数。\n"
            "</strict_constraints>\n\n"
            "<few_shot_examples>\n"
            "User: 我明天想去景德镇玩。\n"
            "Node_Profiler: 为了进行精确的运筹排期，请问您本次出行携带了几件大件行李？是否有老人或小孩同行？\n\n"
            "User: 预算充足，帮我排一下行程。\n"
            "Node_Profiler: 收到预算参数。请补充您确切的游玩时间窗以及行李数量。\n\n"
            "User: 两个书包，想去静安寺。\n"
            "Node_Profiler: 已锁定行李参数。请问本次出行的具体人数是多少？\n"
            "</few_shot_examples>\n\n"
            f"<current_context>\n{current_context}\n</current_context>\n\n"
            "<execution>\n"
            "严格遵守上述矩阵约束。如果所有物理参数（行李、人数、时间窗）都已明确，回复 CONVERGED。"
            "否则，基于用户最新输入生成你的物理追问。\n"
            "</execution>"
        )

        try:
            resp = await self.llm.chat.completions.create(
                model="mimo-v2.5-pro",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
            )
            result = resp.choices[0].message.content
            if result and result.strip():
                cleaned = result.strip()
                if "CONVERGED" in cleaned:
                    for key in self.latent_state:
                        self.latent_state[key]["variance"] = 0.1
                    return "CONVERGED"
                return cleaned
        except Exception:
            pass

        return "为了进行精确的运筹排期，请问您本次出行携带了几件大件行李？是否有老人或小孩同行？"

    def bayesian_update(self, user_choice_text: str) -> None:
        return None

    def export_to_tqem(self) -> Optional[Dict[str, Any]]:
        if not self.is_profile_converged():
            return None

        f_cap = self.latent_state["financial_capacity"]["mu"]
        s_will = self.latent_state["stamina_willingness"]["mu"]

        lambda_loss = 3.5 - (2.0 * f_cap)
        base_limit = 2000.0 + (6000.0 * s_will)

        friction_multiplier = 1.0
        if self.hard_constraints["has_elderly_or_kids"]:
            friction_multiplier *= 0.3
        if self.hard_constraints["luggage_count"] > 0:
            friction_multiplier *= math.exp(-0.4 * self.hard_constraints["luggage_count"])

        final_physical_limit = base_limit * friction_multiplier

        transfer_penalty_amplifier = 1.0
        if self.hard_constraints["luggage_count"] > 0 or self.hard_constraints["has_elderly_or_kids"]:
            transfer_penalty_amplifier = 3.0 + self.hard_constraints["luggage_count"] * 1.5

        return {
            "lambda_loss": round(lambda_loss, 2),
            "max_physical_limit": round(final_physical_limit, 2),
            "transfer_penalty_amplifier": round(transfer_penalty_amplifier, 2),
        }