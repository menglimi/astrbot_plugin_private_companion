"""runtime.budget_cost_microusd 的配置上限必须与紧随其后的 Amount 估值上限一致。

`HostSettings.parse` 先用 `_integer(..., maximum=...)` 校验费用上限，紧接着把它塞进
`Amount(budget_tokens, budget_cost)`，而 `Amount.__post_init__` 硬判 0..10**12。
两处上限若不一致（曾经是 10**15 vs 10**12），10**12+1..10**15 会被 settings 放行、
再被 Amount 以裸 ValueError 拒收，controller 包成 staging_settings_invalid 并把整份
settings 置空 —— 一个字段的取值拖垮全部设置。这里钉住：放行与被拒的分界线只有 10**12 一个。
"""

import json
from pathlib import Path
import unittest

from astrbot_host.settings import HostControlError, HostSettings
from companion_v2.model_gateway.models import Amount

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "_conf_schema.json"
COST_CEILING = 10**12


class BudgetCostMicroUsdBoundTests(unittest.TestCase):
    def test_ceiling_value_parses_and_lands_in_the_budget_policy(self):
        settings = HostSettings.parse({"runtime": {"budget_cost_microusd": COST_CEILING}})
        self.assertEqual(settings.budget.installation.cost_microusd, COST_CEILING)
        self.assertEqual(settings.budget.installation.tokens, 1_000_000)

    def test_zero_and_one_below_the_ceiling_are_accepted(self):
        for value in (0, 1, COST_CEILING - 1):
            with self.subTest(value=value):
                settings = HostSettings.parse({"runtime": {"budget_cost_microusd": value}})
                self.assertEqual(settings.budget.installation.cost_microusd, value)

    def test_above_the_ceiling_is_rejected_by_settings_itself_not_by_amount(self):
        # 10**12+1 与旧的 settings 上限 10**15 都必须由 _integer 抛 HostControlError，
        # 而不是放行后被 Amount 以裸 ValueError 拒收（那会掩盖真正的越界原因）。
        for value in (COST_CEILING + 1, COST_CEILING * 1000, 10**15):
            with self.subTest(value=value):
                with self.assertRaises(HostControlError) as caught:
                    HostSettings.parse({"runtime": {"budget_cost_microusd": value}})
                self.assertEqual(caught.exception.code, "staging_settings_invalid")
                self.assertEqual(str(caught.exception), "staging settings contain an out-of-range integer")

    def test_negative_and_wrong_typed_values_are_rejected(self):
        for value in (-1, True, "100000000", 1.5, None):
            with self.subTest(value=value):
                with self.assertRaises(HostControlError) as caught:
                    HostSettings.parse({"runtime": {"budget_cost_microusd": value}})
                self.assertEqual(caught.exception.code, "staging_settings_invalid")

    def test_amount_is_the_downstream_authority_for_the_same_ceiling(self):
        self.assertEqual(Amount(1, COST_CEILING).cost_microusd, COST_CEILING)
        with self.assertRaises(ValueError):
            Amount(1, COST_CEILING + 1)

    def test_conf_schema_declares_the_same_numeric_bounds(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        field = schema["runtime"]["items"]["budget_cost_microusd"]
        self.assertEqual(field["type"], "int")
        self.assertEqual(field["default"], 100_000_000)
        self.assertEqual(field["min"], 0)
        self.assertEqual(field["max"], 1000000000000)
        self.assertIs(type(field["max"]), int)
        self.assertIs(type(field["min"]), int)
        # 与 settings 的 _integer(minimum=0, maximum=10**12) 一致；上限是单个数字字面量。
        self.assertEqual(field["max"], COST_CEILING)


if __name__ == "__main__":
    unittest.main()
