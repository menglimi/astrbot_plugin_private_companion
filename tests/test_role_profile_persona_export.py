"""Unit tests for deterministic role-profile to AstrBot persona text compilation."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from companion_v2.persona_craft.long_standardizer import STANDARD_SECTIONS
from companion_v2.persona_craft.models import MAX_DRAFT_CHARS
from companion_v2.role_profile.configuration import CONTROL_FIELDS
from companion_v2.role_profile.persona_export import (
    PERSONA_EXPORT_SECTIONS,
    compile_role_profile_to_persona_text,
)


ROOT = Path(__file__).resolve().parents[1]


class RoleProfilePersonaExportTests(unittest.TestCase):
    def test_sections_align_1_to_1_with_persona_workshop_standard_sections(self):
        self.assertEqual(len(PERSONA_EXPORT_SECTIONS), 8)
        section_map = {key: title for key, title, _fields in PERSONA_EXPORT_SECTIONS}
        self.assertEqual(section_map, STANDARD_SECTIONS)

    def test_pure_domain_module_has_zero_astrbot_imports(self):
        source = (ROOT / "companion_v2" / "role_profile" / "persona_export.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith(("astrbot", "astrbot_host")), alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertFalse(node.module.startswith(("astrbot", "astrbot_host")), node.module)

    def test_strictly_filters_all_control_fields_and_optional_image_hint_by_default(self):
        values = {
            "name": "林小满",
            "species": "人类",
            "birthday": "08-05",
            "personality": "嘴硬心软，平时冷静克制。",
            "voice_examples": "「嗯，先歇一会儿吧。」\n「别急，我看着呢。」",
            "image_identity_hint": "黑发红瞳短发，群头像常见猫耳",
            "avatar_data_url": "data:image/jpeg;base64,/9j/4AAQSkZJRg==",
            "main_companion_subject": "user-secret-001",
            "expression_private_source_mode": "selected",
            "expression_private_source_subject_ids": '["u1","u2"]',
            "expression_private_application_mode": "owner",
            "expression_private_application_subject_ids": '["u1"]',
            "worldview_adaptation": "ancient",
            "worldview_custom_note": "INTERNAL_WORLDVIEW_NOTE",
            "persona_inner_voice_prompt": "INTERNAL_INNER_VOICE_SECRET",
        }
        full = compile_role_profile_to_persona_text(values, style="full", include_image_hint=False)
        text = full["text"]
        self.assertIn("## 基本信息", text)
        self.assertIn("- 姓名：林小满", text)
        self.assertIn("- 生日：08-05", text)
        self.assertIn("## 性格特质", text)
        self.assertIn("## 兴趣习惯与表达", text)
        self.assertIn("  「嗯，先歇一会儿吧。」", text)
        self.assertIn("  「别急，我看着呢。」", text)
        self.assertNotIn("## 外貌特征", text)
        self.assertNotIn("黑发红瞳短发", text)
        self.assertNotIn("data:image/jpeg", text)
        self.assertNotIn("user-secret-001", text)
        self.assertNotIn("INTERNAL_WORLDVIEW_NOTE", text)
        self.assertNotIn("INTERNAL_INNER_VOICE_SECRET", text)
        for control_field in CONTROL_FIELDS:
            self.assertNotIn(control_field, text)
        self.assertEqual(full["section_count"], 3)
        self.assertEqual(full["field_count"], 5)
        self.assertEqual(full["max_draft_chars"], MAX_DRAFT_CHARS)

        with_hint = compile_role_profile_to_persona_text(values, style="full", include_image_hint=True)
        self.assertIn("## 外貌特征", with_hint["text"])
        self.assertIn("- 图像识别线索：黑发红瞳短发，群头像常见猫耳", with_hint["text"])
        self.assertEqual(with_hint["section_count"], 4)
        self.assertEqual(with_hint["field_count"], 6)

    def test_concise_mode_and_empty_profile(self):
        values = {
            "name": "小光",
            "occupation": "图书管理员",
            "boundaries": "不代替用户做重大决定\n不编造未发生的事实",
            "key_lore": "常驻旧城图书馆二楼",
        }
        concise = compile_role_profile_to_persona_text(values, style="concise")
        self.assertNotIn("## ", concise["text"])
        self.assertIn("【基本信息】姓名：小光；职业：图书管理员。", concise["text"])
        self.assertIn("【社交距离与边界】互动边界：不代替用户做重大决定 / 不编造未发生的事实。", concise["text"])
        self.assertIn("【长期补充条件】关键设定：常驻旧城图书馆二楼。", concise["text"])
        self.assertEqual(concise["section_count"], 3)
        self.assertEqual(concise["field_count"], 4)

        empty = compile_role_profile_to_persona_text({
            "avatar_data_url": "data:image/jpeg;base64,AAAA",
            "worldview_adaptation": "modern",
            "name": "   \n  ",
        })
        self.assertEqual(empty["text"], "")
        self.assertEqual(empty["section_count"], 0)
        self.assertEqual(empty["field_count"], 0)

        with self.assertRaises(ValueError):
            compile_role_profile_to_persona_text(values, style="invalid")

    def test_python_and_js_persona_export_tables_and_outputs_stay_identical(self):
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node runtime unavailable")
        js_path = ROOT / "pages" / "陪伴小屋" / "role-profile-transfer.js"
        cases = [
            {
                "values": {
                    "name": "林小满",
                    "species": "人类",
                    "gender": "女",
                    "birthday": "08-05",
                    "age": "大学生",
                    "occupation": "乐队吉他手",
                    "identity": "平时低调，熟悉后很护短",
                    "appearance_points": "齐肩黑发",
                    "hair": "黑色短发",
                    "eyes": "琥珀色",
                    "clothing": "宽松卫衣",
                    "appearance": "习惯把袖口卷起",
                    "image_identity_hint": "头像常见黑猫",
                    "personality": "外冷内热\n守约重诺",
                    "emotional_style": "平静克制",
                    "reaction_patterns": "被夸会移开视线",
                    "first_person": "我",
                    "speech_style": "简短自然",
                    "voice_examples": "「嗯，到了说一声。」\n「别熬太晚。」",
                    "signature_phrases": "行吧",
                    "daily_habits": "傍晚去河堤散步",
                    "hobbies": "逛甜品店",
                    "core_values": "守约",
                    "desire": "把每一天过稳当",
                    "motivations": "保护重要的人",
                    "social_distance": "初见克制，熟后自然",
                    "boundaries": "不越界干涉隐私",
                    "taboos": "讨厌敷衍",
                    "world_name": "现代海滨小城",
                    "era": "当代",
                    "tone": "温柔日常",
                    "rules": "遵循现实物理规律",
                    "scenes": "甜品店、排练室",
                    "network": "两位乐队好友",
                    "world_extra": "梅雨季很长",
                    "world": "日常节奏缓慢",
                    "key_lore": "高中时组过乐队",
                    "character_extra": "怕辣但偶尔硬撑",
                    "avatar_data_url": "data:image/jpeg;base64,SECRET",
                    "main_companion_subject": "user-999",
                    "worldview_adaptation": "modern",
                    "worldview_custom_note": "SECRET_NOTE",
                    "persona_inner_voice_prompt": "SECRET_VOICE",
                },
                "style": style,
                "include_image_hint": include_hint,
            }
            for style in ("full", "concise")
            for include_hint in (False, True)
        ]
        cases.append({
            "values": {"avatar_data_url": "data:image/jpeg;base64,AAA", "name": "   \n  "},
            "style": "full",
            "include_image_hint": True,
        })
        probe = (
            "const fs=require('node:fs'), vm=require('node:vm');"
            "const src=fs.readFileSync(process.argv[1],'utf8');"
            "const cases=JSON.parse(process.argv[2]);"
            "const noop=()=>{};"
            "const mkEl=()=>({style:{},dataset:{},children:[],classList:{add:noop,remove:noop,toggle:noop,contains:()=>false},"
            "setAttribute:noop,getAttribute:()=>null,hasAttribute:()=>false,appendChild:c=>c,append:noop,"
            "insertBefore:c=>c,addEventListener:noop,querySelector:()=>null,querySelectorAll:()=>[]});"
            "const sb={document:{head:mkEl(),body:mkEl(),createElement:mkEl,querySelector:()=>null,"
            "querySelectorAll:()=>[],addEventListener:noop},navigator:{},setTimeout,clearTimeout,console};"
            "sb.window=sb; sb.window.CompanionProduct={role:()=>({}),relative:p=>p};"
            "vm.runInNewContext(src,sb,{filename:'role-profile-transfer.js'});"
            "const api=sb.window.CompanionRoleProfileTransfer;"
            "const outputs=cases.map(c=>api.compilePersonaText(c.values,{style:c.style,includeImageHint:c.include_image_hint}));"
            "console.log(JSON.stringify({sections:api.PERSONA_EXPORT_SECTIONS,control_fields:api.CONTROL_FIELDS,outputs}));"
        )
        proc = subprocess.run(
            [node_bin, "-e", probe, str(js_path), json.dumps(cases, ensure_ascii=False)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        js_data = json.loads(proc.stdout)
        py_sections = [
            [sec_key, sec_title, [[fk, fl] for fk, fl in specs]]
            for sec_key, sec_title, specs in PERSONA_EXPORT_SECTIONS
        ]
        self.assertEqual(js_data["sections"], py_sections)
        self.assertEqual(set(js_data["control_fields"]), set(CONTROL_FIELDS))
        for case, js_out in zip(cases, js_data["outputs"]):
            py_out = compile_role_profile_to_persona_text(
                case["values"],
                style=case["style"],
                include_image_hint=case["include_image_hint"],
            )
            self.assertEqual(js_out, py_out)


if __name__ == "__main__":
    unittest.main()
