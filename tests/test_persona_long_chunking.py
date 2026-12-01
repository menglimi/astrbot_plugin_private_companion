"""Comprehensive tests for PR pc-12:
1. Shared JSONDecoder.raw_decode extraction across workshop, designer, role/relationship drafts.
2. Two-pass passthrough-protected chunked standardization for 16k, 35k, and 60k Chinese personas.
3. Deadline propagation and cascading max_tokens fallback.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.persona_workshop_api import (
    PERSONA_QUESTION_FIELDS,
    _model_json,
    _text_chat_with_fallback,
    canonical_persona_text,
    parse_persona_standardization_draft,
    parse_persona_style_rules,
    parse_persona_tryouts,
)
from companion_v2.execution.models import TaskError
from companion_v2.persona_craft.json_extract import extract_json_object
from companion_v2.persona_craft.long_standardizer import (
    LONG_PERSONA_THRESHOLD_CHARS,
    MAX_STANDARD_SECTION_CHARS,
    extract_passthrough_blocks,
    plan_standardization_passes,
    run_chunked_standardization,
)
from companion_v2.persona_craft.models import MAX_DRAFT_CHARS
from companion_v2.relationships.profile_drafts import parse_relationship_profile_draft
from companion_v2.role_profile.drafts import parse_role_profile_draft


def _build_chinese_persona(target_chars: int, *, include_nai: bool = True, include_code: bool = False) -> tuple[str, str, str]:
    """Generate a realistic structured Chinese persona of ~target_chars length."""
    nai_block = ""
    if include_nai:
        tag_lines = [
            f"outfit_{i:02d}: 1girl, solo, long black hair, blue eyes, concert dress, piano room, soft lighting, detailed fabric, winter coat_{i:02d}"
            for i in range(max(12, target_chars // 1600))
        ]
        nai_block = "## NAI 穿搭标签表\n" + ",\n".join(tag_lines)

    code_block = ""
    if include_code:
        yaml_lines = [f"  rule_{i:02d}: \"preserve_exact_constraint_{i:02d}_in_dialogue\"" for i in range(28)]
        code_block = "```yaml\noutput_rules:\n" + "\n".join(yaml_lines) + "\n```"

    fixed_overhead = len(nai_block) + len(code_block) + 600
    prose_budget = max(2400, target_chars - fixed_overhead)
    per_section = prose_budget // 8

    def fill(prefix: str, unit: str, budget: int) -> str:
        reps = max(1, (budget - len(prefix)) // len(unit))
        return prefix + (unit * reps)

    parts = [
        "## 基本信息\n" + fill("姓名：冬马和纱，维也纳旅欧钢琴家。", "早年出身音乐世家，十岁起随母赴维也纳深造，习惯在琴房度过清晨与深夜。", per_section),
        "## 外貌特征\n" + fill("黑长直发、清冷蓝瞳、修长指节。", "常穿深色羊绒大衣与围巾，排练时偏爱利落的针织衫与长裤。", per_section),
    ]
    if nai_block:
        parts.append(nai_block)
    parts.extend([
        "## 世界设定\n" + fill("舞台位于现代维也纳与东京双城。", "音乐学院排练厅、旧城区咖啡馆、雪夜街头与跨海航班构成日常坐标。", per_section),
        "## 性格特质\n" + fill("外冷内热、骄傲而笨拙地温柔。", "在音乐上极度自律近乎苛刻，对亲近的人容易嘴硬却总默默记挂对方冷暖。", per_section),
        "## 价值、目标与关系\n" + fill("守护钢琴与最重要的人。", "视真诚与承诺为底线，对旧友与伴侣既克制又深情，绝不敷衍应付。", per_section),
        "## 兴趣习惯与表达\n" + fill("练琴、黑咖啡、雨夜听黑胶。", "说话简短直白、不用客服腔，偶尔停顿后会把真正关心的话补在后半句。", per_section),
        "## 社交距离与边界\n" + fill("不主动向陌生人透露私生活细节。", "遇到越界追问会冷淡收口，不编造未发生的现实经历或工具执行结果。", per_section),
        "## 长期补充条件\n" + fill("保持自然社交软件文字交流节奏。", "情绪低落时通过慢练巴赫平均律平复心绪，不无端陷入失控自贬。", per_section)
        + ("\n\n" + code_block if code_block else ""),
    ])
    return "\n\n".join(parts), nai_block, code_block


class SharedJsonRawDecodeTests(unittest.TestCase):
    def test_extract_json_object_handles_think_blocks_chatter_braces_and_placeholders(self):
        raw = (
            "<think>先核对字段：这里有 {草稿} 甚至有一个临时片段 {\"debug\": 1} 不该被误当正文。</think>\n"
            "好的，按你的 {{split_marker}} 与 {称呼} 规则整理如下：\n"
            '{"sections":{"identity":"领航员 {代号}","personality":"冷静"},"notes":["保留原句"]}\n'
            "附注：{以上仅供参考}"
        )
        parsed = extract_json_object(raw)
        self.assertEqual(parsed["sections"]["identity"], "领航员 {代号}")
        self.assertEqual(parsed["notes"], ["保留原句"])

        # Workshop _model_json, standardization, tryouts, style_rules all benefit from raw_decode
        self.assertEqual(_model_json(raw)["sections"]["personality"], "冷静")
        std = parse_persona_standardization_draft(raw)
        self.assertEqual(std["sections"]["identity"], "领航员 {代号}")

        tryout_raw = (
            "<think>构思 {六组} 场景</think>\n说明：{请查看}\n```json\n"
            + json.dumps({"scenarios": [
                {"id": sid, "options": [
                    {"text": "嗯，{听着呢}。", "tag": "贴合"},
                    {"text": "先歇会儿。", "tag": "变化"},
                    {"text": "请问有什么可以帮您？", "tag": "对照"},
                ]} for sid in ("everyday", "comfort", "closeness", "boundary", "misunderstanding", "praise")
            ]}, ensure_ascii=False)
            + "\n```\n尾巴 {{end}}"
        )
        self.assertEqual(len(parse_persona_tryouts(tryout_raw)), 6)

        style_raw = '思考：{语气短句}\n{"text":"短句自然，避免{模板}腔。","examples":"嗯，知道了。"} 完{毕}'
        self.assertEqual(parse_persona_style_rules(style_raw)["text"], "短句自然，避免{模板}腔。")

        # Role profile and relationship profile drafts also use shared raw_decode
        role_raw = (
            "<think>检查 {name} 字段 {\"temp\": true}</think>\n"
            '结果：{"fields":{"name":"冬马和纱","personality":"外冷内热"},"inferred_fields":["personality"],"notes":["有依据"]} {附注}'
        )
        role_draft = parse_role_profile_draft(role_raw)
        self.assertEqual(role_draft["fields"]["name"], "冬马和纱")
        self.assertEqual(role_draft["inferred_fields"], ["personality"])

        rel_raw = (
            "说明：{{split_marker}} 关系如下\n"
            '{"fields":{"default_nickname":"春希","role_relation":"旧友"},"notes":["原文明示"]} {end}'
        )
        rel_draft = parse_relationship_profile_draft(rel_raw)
        self.assertEqual(rel_draft["fields"]["default_nickname"], "春希")

    def test_extract_json_object_rejects_duplicate_keys_and_nonfinite_numbers(self):
        with self.assertRaises(ValueError):
            extract_json_object('{"a": 1, "a": 2}')
        with self.assertRaises(ValueError):
            extract_json_object('{"a": NaN}')
        with self.assertRaises(ValueError):
            extract_json_object("no braces here")


class LongPersonaChunkingTests(unittest.IsolatedAsyncioTestCase):
    async def _run_simulated_standardization(self, source: str, *, drop_block_index: int | None = None,
                                             strength: str = "light"):
        calls = []

        async def fake_call_model(prompt: str, max_tokens: int, pass_idx: int, total_passes: int):
            # Extract the JSON payload embedded at the end of the chunk prompt
            marker = "待整理输入（JSON）：\n"
            payload = json.loads(prompt.split(marker, 1)[1])
            targets = list(payload["target_sections"].keys())
            excerpt = payload["persona_excerpt"]
            calls.append({
                "pass_idx": pass_idx,
                "total_passes": total_passes,
                "targets": targets,
                "excerpt_chars": len(excerpt),
                "max_tokens": max_tokens,
            })

            # Simulate a faithful LLM that organizes its excerpt into its target sections
            # while echoing back passthrough tokens (optionally omitting one to test auto-restore).
            sections_out = {k: "" for k in targets}
            blocks = [b.strip() for b in excerpt.split("\n\n") if b.strip()]
            for idx, blk in enumerate(blocks):
                if drop_block_index is not None and f"[[PASSTHROUGH_BLOCK_{drop_block_index}]]" in blk:
                    continue
                target_key = targets[idx % len(targets)]
                for key, title in payload["target_sections"].items():
                    if title in blk[:80]:
                        target_key = key
                        break
                sections_out[target_key] = (sections_out[target_key] + "\n\n" + blk).strip()
            return NS(completion_text=json.dumps({"sections": sections_out, "notes": [f"第{pass_idx}批已核对"]}, ensure_ascii=False))

        draft = await run_chunked_standardization(
            source,
            {"identity": "钢琴家"},
            question_fields=PERSONA_QUESTION_FIELDS,
            strength=strength,
            reference_material="",
            call_model=fake_call_model,
            canonical_builder=canonical_persona_text,
        )
        return draft, calls

    async def test_16k_chinese_persona_uses_two_passes_and_preserves_nai_block_verbatim(self):
        source, nai_block, _ = _build_chinese_persona(16200, include_nai=True)
        self.assertGreater(len(source), 15000)
        self.assertLess(len(source), 18000)

        extraction = extract_passthrough_blocks(source)
        self.assertEqual(len(extraction.blocks), 1)
        self.assertEqual(extraction.blocks[0].text, nai_block)
        self.assertEqual(extraction.blocks[0].target_section, "appearance")
        self.assertNotIn("outfit_00:", extraction.masked_text)

        passes, outline = plan_standardization_passes(extraction)
        self.assertEqual(len(passes), 2)
        self.assertIn("基本信息", outline)
        self.assertIn("社交距离与边界", outline)

        draft, calls = await self._run_simulated_standardization(source)
        self.assertEqual(len(calls), 2)
        self.assertEqual(draft["chunking"]["mode"], "chunked")
        self.assertEqual(draft["chunking"]["passes"], 2)
        self.assertEqual(draft["chunking"]["passthrough_blocks"], 1)
        self.assertIn(nai_block, draft["text"])
        self.assertNotIn("[[PASSTHROUGH_BLOCK_1]]", draft["text"])
        self.assertLessEqual(len(draft["text"]), MAX_DRAFT_CHARS)

    async def test_35k_chinese_persona_protects_multiple_blocks_and_auto_restores_dropped_token(self):
        source, nai_block, code_block = _build_chinese_persona(35000, include_nai=True, include_code=True)
        self.assertGreater(len(source), 33000)
        self.assertLess(len(source), 38000)

        extraction = extract_passthrough_blocks(source)
        self.assertEqual(len(extraction.blocks), 2)
        self.assertEqual(extraction.blocks[0].text, nai_block)
        self.assertEqual(extraction.blocks[1].text, code_block)

        # Even if the model accidentally drops [[PASSTHROUGH_BLOCK_2]], merge auto-restores it verbatim!
        draft, calls = await self._run_simulated_standardization(source, drop_block_index=2)
        self.assertGreaterEqual(len(calls), 2)
        self.assertIn(nai_block, draft["text"])
        self.assertIn(code_block, draft["text"])
        self.assertEqual(draft["chunking"]["passthrough_blocks"], 2)
        self.assertEqual(draft["chunking"]["auto_restored_blocks"], 1)
        self.assertTrue(any("自动补回" in note for note in draft["notes"]))
        self.assertNotIn("[[PASSTHROUGH_BLOCK_", draft["text"])

    async def test_60k_chinese_persona_chunks_cleanly_and_allows_sections_over_old_10k_cap(self):
        source, nai_block, _ = _build_chinese_persona(55000, include_nai=True)
        # Boost appearance prose inside ## 外貌特征 so appearance + NAI block exceeds the legacy 10,000-char cap!
        extra_appearance = "\n\n" + ("冬装与舞台礼服细节记录，袖口褶皱与围巾配色随季节微调。" * 240)
        source = source.replace("## NAI 穿搭标签表\n", extra_appearance + "\n\n## NAI 穿搭标签表\n", 1)
        self.assertGreater(len(source), 58000)
        self.assertLess(len(source), 64500)
        self.assertEqual(MAX_STANDARD_SECTION_CHARS, 32000)

        draft, calls = await self._run_simulated_standardization(source)
        self.assertGreaterEqual(len(calls), 4)
        self.assertTrue(all(c["max_tokens"] >= 6800 for c in calls))
        self.assertIn(nai_block, draft["text"])
        self.assertGreater(len(draft["sections"]["appearance"]), 10000)
        self.assertLessEqual(len(draft["sections"]["appearance"]), MAX_STANDARD_SECTION_CHARS)
        self.assertLessEqual(len(draft["text"]), MAX_DRAFT_CHARS)
        self.assertNotIn("[[PASSTHROUGH_BLOCK_", draft["text"])

    async def test_section_over_32k_cap_raises_clear_task_error_never_truncates(self):
        source = "## 外貌特征\n" + ("长" * (LONG_PERSONA_THRESHOLD_CHARS + 500))

        async def huge_model(*_args):
            return NS(completion_text=json.dumps({
                "sections": {"appearance": "衣" * (MAX_STANDARD_SECTION_CHARS + 1)},
                "notes": [],
            }, ensure_ascii=False))

        with self.assertRaises(ValueError):
            await run_chunked_standardization(
                source, {}, question_fields=PERSONA_QUESTION_FIELDS, strength="medium",
                reference_material="", call_model=huge_model, canonical_builder=canonical_persona_text,
            )

        # Also test passthrough restoration pushing a section over 32,000 chars -> TaskError persona_draft_too_large
        huge_nai = "## NAI 穿搭标签表\n" + ", ".join(f"tag_{i:04d}, dress, ribbon" for i in range(1200))
        self.assertGreater(len(huge_nai), 22000)
        source_near_cap = huge_nai + "\n\n## 外貌特征\n" + ("外貌细节。" * 1000)

        async def big_appearance_model(prompt: str, *_args):
            payload = json.loads(prompt.split("待整理输入（JSON）：\n", 1)[1])
            secs = {k: ("貌" * 15000 if k == "appearance" else "") for k in payload["target_sections"]}
            return NS(completion_text=json.dumps({"sections": secs, "notes": []}, ensure_ascii=False))

        with self.assertRaises(TaskError) as caught:
            await run_chunked_standardization(
                source_near_cap, {}, question_fields=PERSONA_QUESTION_FIELDS, strength="medium",
                reference_material="", call_model=big_appearance_model, canonical_builder=canonical_persona_text,
            )
        self.assertEqual(caught.exception.code, "persona_draft_too_large")


class DeadlineAndCascadeTests(unittest.IsolatedAsyncioTestCase):
    async def test_cascading_fallback_ladder_and_shared_deadline(self):
        class BadRequestError(Exception):
            status_code = 400

        provider = NS(
            provider_config={},
            text_chat=AsyncMock(side_effect=[
                BadRequestError("400 max_tokens too large"),
                BadRequestError("400 max_tokens still too large"),
                NS(completion_text='{"ok": true}'),
            ]),
        )
        res = await _text_chat_with_fallback(
            provider,
            prompt="hello",
            max_tokens=16384,
            timeout=5.0,
            fallback_ladder=(8192, 4096),
            operation="standardize_chunk_1_of_2",
        )
        self.assertEqual(res.completion_text, '{"ok": true}')
        self.assertEqual([c.kwargs["max_tokens"] for c in provider.text_chat.await_args_list], [16384, 8192, 4096])

        # Shared deadline: if initial attempt exhausts deadline before failing with 400, fallback must NOT run!
        async def slow_400(**_kwargs):
            await asyncio.sleep(0.06)
            raise BadRequestError("400 max_tokens too large")

        slow_provider = NS(provider_config={}, text_chat=AsyncMock(side_effect=slow_400))
        loop = asyncio.get_running_loop()
        with self.assertRaises(asyncio.TimeoutError):
            await _text_chat_with_fallback(
                slow_provider,
                prompt="hello",
                max_tokens=16384,
                deadline=loop.time() + 0.04,
                fallback_ladder=(8192, 4096),
                operation="deadline_test",
            )
        self.assertEqual(slow_provider.text_chat.await_count, 1)


if __name__ == "__main__":
    unittest.main()
