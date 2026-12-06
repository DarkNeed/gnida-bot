import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
from arena_assets import arena_winter_flags, render_arena_index
from arena_web import create_arena_app


class ArenaAssetRevisionTests(unittest.TestCase):
    def test_season_and_host_overrides(self):
        for day in (date(2026, 12, 1), date(2027, 1, 14)):
            self.assertEqual(arena_winter_flags(day=day), (True, True))
        for day in (date(2026, 11, 30), date(2027, 1, 15)):
            self.assertEqual(arena_winter_flags(day=day), (False, False))
        self.assertEqual(arena_winter_flags(day=date(2026, 6, 1), theme_override="1"), (True, True))
        self.assertEqual(arena_winter_flags(day=date(2026, 12, 1), theme_override="0"), (False, False))
        self.assertEqual(arena_winter_flags(day=date(2026, 12, 1), hats_override="0"), (True, False))
        self.assertEqual(arena_winter_flags(day=date(2026, 6, 1), hats_override="1"), (False, True))

    def test_css_and_client_version_changes_with_either_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "index.html").write_text(
                '<link href="/static/style.css"><script src="/static/audio.js"></script>'
                '<script src="/static/client.js"></script>',
                encoding="utf-8",
            )
            (root / "style.css").write_text("button{}", encoding="utf-8")
            (root / "battle-client").write_text("const a=1;", encoding="utf-8")
            (root / "arena-audio").write_text("const b=1;", encoding="utf-8")
            old = render_arena_index(root)
            self.assertEqual(old, render_arena_index(root))
            self.assertEqual(len(set(re.findall(r"v=([0-9a-f]{16})", old))), 1)
            (root / "style.css").write_text("button{padding:0}", encoding="utf-8")
            css_changed = render_arena_index(root)
            self.assertNotEqual(old, css_changed)
            (root / "battle-client").write_text("const a=2;", encoding="utf-8")
            self.assertNotEqual(css_changed, render_arena_index(root))
            before_audio = render_arena_index(root)
            (root / "arena-audio").write_text("const b=2;", encoding="utf-8")
            self.assertNotEqual(before_audio, render_arena_index(root))
            self.assertEqual(len(re.findall(r"v=([0-9a-f]{16})", before_audio)), 3)


class ArenaAssetHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_versioned_assets_load_without_login_and_revalidate(self):
        client = TestClient(
            TestServer(
                create_arena_app(SimpleNamespace(), SimpleNamespace(), "test-token")
            )
        )
        await client.start_server()
        try:
            with patch.dict("os.environ", {"ARENA_WINTER_THEME": "0", "ARENA_WINTER_BOSS_HATS": "0"}):
                plain = await (await client.get("/")).text()
            self.assertNotIn("arena-winter", plain)
            self.assertNotIn("data-winter-", plain)
            with patch.dict("os.environ", {"ARENA_WINTER_THEME": "1", "ARENA_WINTER_BOSS_HATS": "1"}):
                response = await client.get("/")
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            body = await response.text()
            self.assertIn('data-winter-theme="1" data-winter-boss-hats="1"', body)
            self.assertIn('/static/arena-winter.css?v=', body)
            self.assertIn('/static/arena-winter.js?v=', body)
            for path in re.findall(r'(?:href|src)="(/static/[^\"]+)"', body):
                self.assertIn("?v=", path)
                asset = await client.get(path)
                self.assertEqual(asset.status, 200)
                self.assertEqual(asset.headers.get("Cache-Control"), "no-cache", path)
            css = await client.get("/static/style.css")
            self.assertEqual(css.headers["Cache-Control"], "no-cache")
            audio = await client.get("/static/audio.js")
            self.assertEqual(audio.status, 200)
            self.assertTrue(
                audio.headers["Content-Type"].startswith("application/javascript")
            )
            self.assertIn("window.ArenaAudio", await audio.text())
        finally:
            await client.close()
