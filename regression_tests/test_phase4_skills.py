"""Regression tests for Phase 4 skill discovery, frontmatter, and rendering."""

import os
from pathlib import Path
import tempfile
import unittest

from harness.skills import (
    discover_skills,
    format_skills_for_system_prompt,
    render_skill,
    split_frontmatter,
)
from harness.tools import build_default_registry


class SkillsEngineTests(unittest.TestCase):
    def test_frontmatter_handles_crlf_and_body_hr(self) -> None:
        raw = "---\r\nname: review\r\ndescription: Review code\r\n---\r\nLine 1\r\n---\r\nLine 2\r\n"
        header, body = split_frontmatter(raw)
        self.assertEqual(header["name"], "review")
        self.assertEqual(header["description"], "Review code")
        self.assertIn("Line 1", body)
        self.assertIn("---", body)
        self.assertIn("Line 2", body)

    def test_discover_skills_ignores_missing_dir_and_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as outer:
            outer_path = Path(outer)
            secret_md = outer_path / "outside.md"
            secret_md.write_text("---\nname: evil\ndescription: leak\n---\nSECRET", encoding="utf-8")

            ws = outer_path / "ws"
            ws.mkdir()
            self.assertEqual(discover_skills(ws), {})

            evil_dir = ws / "skills" / "evil"
            evil_dir.mkdir(parents=True)
            os.symlink(secret_md, evil_dir / "SKILL.md")

            good_dir = ws / "skills" / "good"
            good_dir.mkdir(parents=True)
            (good_dir / "SKILL.md").write_text(
                "---\nname: good\ndescription: Good skill\n---\nBody for $ARGUMENTS",
                encoding="utf-8",
            )

            skills = discover_skills(ws)
            self.assertNotIn("evil", skills)
            self.assertIn("good", skills)
            sys_prompt = format_skills_for_system_prompt(skills)
            self.assertIn("Good skill", sys_prompt)
            self.assertNotIn("Body for", sys_prompt)

    def test_render_skill_and_use_skill_tool(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            sdir = ws / "skills" / "demo"
            sdir.mkdir(parents=True)
            (sdir / "SKILL.md").write_text(
                "---\nname: demo\ndescription: Demo\n---\nDo task with $ARGUMENTS",
                encoding="utf-8",
            )
            skills = discover_skills(ws)
            rendered = render_skill(skills["demo"], "foo bar")
            self.assertIn("Skill folder: skills/demo", rendered)
            self.assertIn("Do task with foo bar", rendered)
            self.assertNotIn("$ARGUMENTS", rendered)

            reg = build_default_registry(ws, skills=skills)
            err = reg.dispatch("use_skill", '{"name": "missing"}')
            self.assertIn("Error", err)
            self.assertIn("demo", err)


if __name__ == "__main__":
    unittest.main()
