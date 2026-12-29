"""AI 多配置：目录、密钥脱敏、优先级 / 回退链路、环境变量兼容与通用调用。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from oilfield_core import ai_config, llm

_ENV_KEYS = (
    "DEEPSEEK_API_KEY",
    "XFYUN_MAAS_API_KEY",
    "OPENAI_API_KEY",
    "AI_API_KEY",
    "LLM_PROVIDER",
)


class AiConfigTestBase(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.config_path = Path(self._tmpdir.name) / "ai_config.json"
        env = {key: "" for key in _ENV_KEYS}
        env["AI_CONFIG_PATH"] = str(self.config_path)
        self._env = patch.dict(os.environ, env, clear=False)
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmpdir.cleanup()

    def save(self, profiles, mode="auto", active_id=""):
        return ai_config.save_config(
            {"mode": mode, "active_id": active_id, "profiles": profiles}
        )


class TestCatalog(AiConfigTestBase):
    def test_catalog_marks_supported_ais(self):
        catalog = ai_config.provider_catalog()
        self.assertEqual(len(catalog), 10)
        presets = {item["preset"] for item in catalog}
        self.assertTrue({"deepseek", "xfyun_maas", "openai", "qwen", "zhipu", "moonshot"} <= presets)
        self.assertEqual({item["support"] for item in catalog}, {"native", "compatible", "local", "custom"})
        deepseek = next(item for item in catalog if item["preset"] == "deepseek")
        ollama = next(item for item in catalog if item["preset"] == "ollama")
        self.assertEqual(deepseek["support_label"], "原生支持")
        self.assertEqual(ollama["support_label"], "本地部署")
        self.assertFalse(ollama["api_key_required"])

    def test_empty_config_uses_rules(self):
        view = ai_config.public_config()
        self.assertFalse(view["effective"]["available"])
        self.assertEqual(view["effective"]["fallback"], "rules")


class TestConfigPersistence(AiConfigTestBase):
    def test_multi_profiles_masked_and_ordered(self):
        view = self.save(
            [
                {
                    "id": "p_backup",
                    "name": "Kimi 备用",
                    "preset": "moonshot",
                    "enabled": True,
                    "api_key": "sk-moonshot-secret-123456",
                },
                {
                    "id": "p_main",
                    "name": "DeepSeek 主力",
                    "preset": "deepseek",
                    "enabled": True,
                    "api_key": "sk-deepseek-secret-123456",
                },
            ],
            active_id="p_main",
        )
        self.assertEqual([p["id"] for p in view["profiles"]], ["p_backup", "p_main"])
        self.assertEqual([p["id"] for p in view["effective"]["chain"]], ["p_main", "p_backup"])
        self.assertEqual(view["effective"]["provider"], "deepseek")
        self.assertTrue(all(p["api_key_set"] for p in view["profiles"]))
        serialized = json.dumps(view, ensure_ascii=False)
        self.assertNotIn("sk-deepseek-secret-123456", serialized)
        self.assertNotIn("sk-moonshot-secret-123456", serialized)
        self.assertTrue(any("•" in p["api_key_masked"] for p in view["profiles"]))
        raw = self.config_path.read_text(encoding="utf-8")
        self.assertIn("sk-deepseek-secret-123456", raw)

    def test_blank_key_preserves_and_clear_removes(self):
        self.save(
            [
                {
                    "id": "p_one",
                    "name": "OpenAI",
                    "preset": "openai",
                    "enabled": True,
                    "api_key": "sk-keep-me-12345678",
                }
            ]
        )
        view = self.save([{"id": "p_one", "name": "OpenAI", "preset": "openai", "enabled": True}])
        self.assertTrue(view["profiles"][0]["api_key_set"])
        view = self.save(
            [
                {
                    "id": "p_one",
                    "name": "OpenAI",
                    "preset": "openai",
                    "enabled": True,
                    "api_key": "",
                    "clear_api_key": True,
                }
            ]
        )
        self.assertFalse(view["profiles"][0]["api_key_set"])
        self.assertEqual(view["profiles"][0]["status"], "missing_key")

    def test_skips_profile_without_key(self):
        view = self.save(
            [
                {"id": "p_ready", "name": "Ollama", "preset": "ollama", "enabled": True},
                {"id": "p_nokey", "name": "Kimi", "preset": "moonshot", "enabled": True},
            ]
        )
        self.assertEqual([p["id"] for p in view["effective"]["chain"]], ["p_ready"])
        self.assertEqual(view["profiles"][1]["status_label"], "缺少密钥")
        self.assertEqual(view["effective"]["skipped"][0]["id"], "p_nokey")

    def test_env_fallback_when_profile_has_no_key(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-env-deepseek-abcdef"
        view = self.save([{"id": "p_env", "name": "DeepSeek", "preset": "deepseek", "enabled": True}])
        profile = view["profiles"][0]
        self.assertEqual(profile["status"], "ready")
        self.assertEqual(profile["api_key_source"], "env")
        self.assertEqual(view["effective"]["source"], "env")

    def test_implicit_env_profile_without_saved_config(self):
        os.environ["XFYUN_MAAS_API_KEY"] = "xfyun-env-secret-abcdef"
        view = ai_config.public_config()
        self.assertTrue(view["effective"]["available"])
        self.assertEqual(view["effective"]["provider"], "xfyun_maas")
        self.assertEqual(view["effective"]["chain"][0]["id"], "env-xfyun_maas")

    def test_mode_off_disables_chain(self):
        view = self.save(
            [{"id": "p_one", "name": "Ollama", "preset": "ollama", "enabled": True}],
            mode="off",
        )
        self.assertFalse(view["effective"]["available"])
        self.assertEqual(view["effective"]["chain"], [])

    def test_validation(self):
        with self.assertRaises(ai_config.AiConfigError):
            self.save([{"name": "自定义", "preset": "custom", "base_url": "", "model": ""}])
        with self.assertRaises(ai_config.AiConfigError):
            self.save(
                [
                    {
                        "name": "坏地址",
                        "preset": "custom",
                        "base_url": "ftp://example.com",
                        "model": "x",
                    }
                ]
            )
        with self.assertRaises(ai_config.AiConfigError):
            self.save([{"name": "x", "preset": "deepseek"}], mode="invalid")


class TestGenericCall(AiConfigTestBase):
    def _response(self, content='{"ok": true}'):
        resp = MagicMock()
        resp.ok = True
        resp.json.return_value = {
            "choices": [{"message": {"content": content}}],
            "model": "mock-model",
            "usage": {"total_tokens": 12},
        }
        return resp

    @patch("oilfield_core.llm.requests.post")
    def test_deepseek_uses_json_mode(self, post):
        post.return_value = self._response()
        out = llm.call_llm_profile(
            {
                "mode": "deepseek",
                "api_key": "sk-test",
                "base_url": "https://api.deepseek.com",
                "model": "deepseek-chat",
                "resource_id": "",
            },
            "hello",
        )
        self.assertEqual(out, {"ok": True})
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.deepseek.com/chat/completions")
        self.assertEqual(kwargs["json"]["response_format"], {"type": "json_object"})
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer sk-test")
        self.assertNotIn("lora_id", kwargs["headers"])

    @patch("oilfield_core.llm.requests.post")
    def test_xfyun_uses_lora_header_and_no_json_mode(self, post):
        post.return_value = self._response()
        llm.call_llm_profile(
            {
                "mode": "xfyun_maas",
                "api_key": "xf-test",
                "base_url": "https://maas-api.cn-huabei-1.xf-yun.com/v2",
                "model": "xopqwen35v35b",
                "resource_id": "123",
            },
            "hello",
        )
        _, kwargs = post.call_args
        self.assertEqual(kwargs["headers"]["lora_id"], "123")
        self.assertNotIn("response_format", kwargs["json"])
        self.assertTrue(kwargs["json"]["search_disable"])

    @patch("oilfield_core.llm.requests.post")
    def test_probe_returns_reply(self, post):
        post.return_value = self._response("OK")
        result = llm.probe_profile(
            {
                "mode": "openai_compatible",
                "api_key": "",
                "base_url": "http://127.0.0.1:11434/v1",
                "model": "qwen2.5:7b",
                "resource_id": "",
            }
        )
        self.assertEqual(result["reply"], "OK")
        self.assertEqual(result["model"], "mock-model")
        _, kwargs = post.call_args
        self.assertNotIn("Authorization", kwargs["headers"])

    @patch("oilfield_core.llm.requests.post")
    def test_http_error_wrapped(self, post):
        resp = MagicMock()
        resp.ok = False
        resp.status_code = 401
        resp.text = '{"error":"bad key"}'
        post.return_value = resp
        with self.assertRaises(llm.LlmError) as ctx:
            llm.call_llm_profile(
                {
                    "mode": "deepseek",
                    "api_key": "sk-bad",
                    "base_url": "https://api.deepseek.com",
                    "model": "deepseek-chat",
                },
                "hello",
            )
        self.assertIn("HTTP 401", str(ctx.exception))
        self.assertNotIn("sk-bad", str(ctx.exception))

    @patch("oilfield_core.llm.call_llm_profile")
    def test_fallback_to_next_profile(self, call_profile):
        call_profile.side_effect = [llm.LlmError("first failed"), {"ok": True}]
        profiles = [
            {"name": "主配置", "preset": "deepseek"},
            {"name": "备用配置", "preset": "openai_compatible"},
        ]
        parsed, used, attempts = llm.call_profiles_with_fallback(profiles, "hello", model_override="m2")
        self.assertEqual(parsed, {"ok": True})
        self.assertEqual(used["name"], "备用配置")
        self.assertEqual(used["model"], "m2")
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0]["profile"], "主配置")
        self.assertIn("first failed", attempts[0]["error"])

    @patch("oilfield_core.llm.call_llm_profile", side_effect=llm.LlmError("all down"))
    def test_fallback_returns_none_when_all_fail(self, _call_profile):
        parsed, used, attempts = llm.call_profiles_with_fallback(
            [{"name": f"p{i}", "preset": "deepseek"} for i in range(4)], "hello"
        )
        self.assertIsNone(parsed)
        self.assertIsNone(used)
        self.assertEqual(len(attempts), 3)


if __name__ == "__main__":
    unittest.main()
