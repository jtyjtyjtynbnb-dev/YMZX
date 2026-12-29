"""轻量冒烟：验证 Vue 单页产物、系统接口、旧地址跳转与时间标签（不依赖数据库）。"""
import re
import unittest
from unittest.mock import MagicMock, patch

# 必须在 import app 之前 patch，避免本机缺少 libpq / psycopg2 DLL 时导入失败
_engine_patcher = patch("sqlalchemy.create_engine", return_value=MagicMock())
_engine_patcher.start()

import app as app_module  # noqa: E402
import werkzeug  # noqa: E402

app_module.ensure_schema = lambda: None  # type: ignore[assignment]
# Flask 2.2 + 新版 Werkzeug 无 __version__，test_client 会报错
if not hasattr(werkzeug, "__version__"):
    werkzeug.__version__ = "3.0.0"  # type: ignore[attr-defined]


class TestSmokeRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        _engine_patcher.stop()

    def test_health(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"ok", r.data)

    def test_spa_shell(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"YMZX", r.data)
        self.assertIn(b'id="app"', r.data)
        self.assertIn(b"/ui/", r.data)

    def test_frontend_bundle(self):
        """Vite 产物可访问：从 index.html 取出 /ui/ 脚本并请求。"""
        index = self.client.get("/")
        match = re.search(rb'src="(/ui/[^"]+\.js)"', index.data)
        self.assertIsNotNone(match, "index.html 缺少 Vite 入口脚本")
        bundle = self.client.get(match.group(1).decode())
        self.assertEqual(bundle.status_code, 200)
        self.assertIn(b"createApp", bundle.data)

    def test_system_api(self):
        meta = self.client.get("/api/meta")
        self.assertEqual(meta.status_code, 200)
        self.assertEqual(meta.get_json()["version"], "1.0.0")
        routes = self.client.get("/api/routes").get_json()
        self.assertTrue(any(item["rule"] == "/api/monitoring/state" for item in routes["routes"]))
        self.assertTrue(any(item["rule"] == "/api/ai/config" for item in routes["routes"]))
        diagnostics = self.client.get("/api/diagnostics").get_json()
        self.assertTrue(any(check["name"] == "数据库连接" for check in diagnostics["checks"]))

    def test_ai_config_api(self):
        """AI 支持目录与多配置读取可用，且公开响应不含明文密钥字段。"""
        providers = self.client.get("/api/ai/providers").get_json()
        self.assertEqual(providers["ok"], True)
        self.assertEqual(len(providers["catalog"]), 10)
        self.assertTrue(all(item["support_label"] for item in providers["catalog"]))

        config = self.client.get("/api/ai/config").get_json()
        self.assertEqual(config["ok"], True)
        self.assertEqual(len(config["catalog"]), 10)
        self.assertIn("effective", config)
        for profile in config["profiles"]:
            self.assertNotIn("api_key", profile)
            self.assertIn("api_key_masked", profile)

    def test_legacy_pages_redirect(self):
        for path, route in (
            ("/map/", "map"),
            ("/dashboard/", "overview"),
            ("/monitor/", "process"),
            ("/worker/", "worker"),
            ("/report/", "analysis"),
        ):
            r = self.client.get(path, follow_redirects=False)
            self.assertIn(r.status_code, (301, 302, 308), path)
            self.assertIn("/#/" + route, r.headers.get("Location", ""), path)

    def test_map_timestamp_labels(self):
        """SQLite 里 ts 是 TEXT；地图最新时间与曲线横轴不能再退化成序号。"""
        self.assertEqual(
            app_module._ts_to_iso("2026-11-08T06:58:05Z"), "2026-11-08T06:58:05Z"
        )
        self.assertIsNone(app_module._ts_to_iso(None))
        self.assertEqual(
            app_module._ts_chart_label("2026-11-08T06:58:05Z"), "11-08 06:58"
        )


if __name__ == "__main__":
    unittest.main()
