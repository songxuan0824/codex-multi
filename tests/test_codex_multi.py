import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import codex_multi as cm  # noqa: E402


class CodexMultiUnitTests(unittest.TestCase):
    def test_slugify_and_validate_slug(self) -> None:
        self.assertEqual(cm.validate_slug(cm.slugify("work-1")), "work-1")
        cn_slug = cm.validate_slug(cm.slugify("备用号1"))
        self.assertRegex(cn_slug, r"^[a-z0-9][a-z0-9_-]{0,31}$")

        self.assertEqual(cm.validate_slug("Work_1"), "work_1")
        for bad in ("../evil", "/abs/path", "-leading", "a/b", "has space", ""):
            with self.assertRaises(ValueError):
                cm.validate_slug(bad)

    def test_auto_badge_cjk_and_english(self) -> None:
        self.assertEqual(cm.auto_badge("主"), "主")
        self.assertEqual(cm.auto_badge("备用2"), "备2")
        self.assertEqual(cm.auto_badge("work"), "work")
        self.assertEqual(cm.auto_badge("Account3"), "A3")

    def test_mask_email_privacy(self) -> None:
        self.assertEqual(cm.mask_email("alice.dev@example.com"), "alic***@example.com")
        self.assertEqual(cm.mask_email("bob@example.com"), "bo***@example.com")
        self.assertEqual(cm.mask_email("bob@example.com", show_full=True), "bob@example.com")

    def test_adapt_config_toml_shared_vs_isolated(self) -> None:
        primary_home = Path("/Users/tester/.codex")
        target_home = Path("/Users/tester/.codex-profiles/acc2/home")
        raw = (
            'model = "gpt-5"\n'
            "\n"
            "[mcp_servers.node_repl.env]\n"
            'CODEX_HOME = "/Users/tester/.codex"\n'
            'NODE_REPL_TRUSTED_CODE_PATHS = "/Users/tester/.codex:/opt/modules"\n'
            "\n"
            "[marketplaces.openai-bundled]\n"
            'source = "/Users/tester/.codex/.tmp/bundled"\n'
        )

        shared = cm.adapt_config_toml_for_profile(
            raw, target_home=target_home, share_history=True, primary_home=primary_home
        )
        self.assertIn('sqlite_home = "/Users/tester/.codex"', shared)
        self.assertIn(f'CODEX_HOME = "{target_home}"', shared)
        self.assertIn(f'NODE_REPL_TRUSTED_CODE_PATHS = "{target_home}:{primary_home}:/opt/modules"', shared)
        self.assertIn(f'source = "{target_home}/.tmp/bundled"', shared)

        isolated = cm.adapt_config_toml_for_profile(
            shared, target_home=target_home, share_history=False, primary_home=primary_home
        )
        self.assertNotIn("sqlite_home", isolated)
        self.assertIn(f'CODEX_HOME = "{target_home}"', isolated)

    def test_extract_extra_project_blocks(self) -> None:
        primary_toml = '[projects."/repo/a"]\ntrust_level = "trusted"\n'
        existing_toml = (
            '[projects."/repo/a"]\ntrust_level = "trusted"\n\n'
            '[projects."/repo/only-in-profile"]\ntrust_level = "trusted"\n'
        )
        extra = cm.extract_extra_project_blocks(existing_toml, primary_toml)
        self.assertIn('[projects."/repo/only-in-profile"]', extra)
        self.assertNotIn('[projects."/repo/a"]', extra)

    def test_clean_stale_singleton_locks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ud = Path(tmp) / "user-data"
            ud.mkdir()
            lock = ud / "SingletonLock"
            lock.symlink_to("Old-MacBook.local-99999")
            profile = {"mode": "isolated", "user_data": str(ud)}
            self.assertTrue(cm.clean_stale_singleton_locks(profile))
            self.assertFalse(lock.is_symlink())

    def test_bilingual_cli_help_and_completions(self) -> None:
        script = str(REPO_ROOT / "codex_multi.py")
        env_en = {**os.environ, "CODEX_MULTI_LANG": "en"}
        out_en = subprocess.check_output([sys.executable, script, "--help"], env=env_en, text=True)
        self.assertIn("Multi-account parallel desktop launcher", out_en)

        env_zh = {**os.environ, "CODEX_MULTI_LANG": "zh"}
        out_zh = subprocess.check_output([sys.executable, script, "--help"], env=env_zh, text=True)
        self.assertIn("多账号同屏并行管理工具", out_zh)

        comp_zsh = subprocess.check_output([sys.executable, script, "completions", "zsh"], env=env_en, text=True)
        self.assertIn("#compdef codex-multi", comp_zsh)


if __name__ == "__main__":
    unittest.main()
