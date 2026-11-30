import unittest
from unittest.mock import patch

from app.config import Config, ConfigError
from app.telegram.sender import TelegramSender


class TelegramTransportTest(unittest.IsolatedAsyncioTestCase):
    async def test_transport_modes(self):
        worker = "https://relay.example.test/"
        proxy = "http://127.0.0.1:10809"
        for api_base, proxy_url, keepalive, host, force_close in (
            (None, None, None, "https://api.telegram.org", False),
            (None, proxy, None, "https://api.telegram.org", False),
            (worker, None, None, worker.rstrip("/"), True),
            (worker, None, True, worker.rstrip("/"), False),
            (None, proxy, False, "https://api.telegram.org", True),
        ):
            with self.subTest(api_base=api_base, proxy=proxy_url, keepalive=keepalive):
                sender = TelegramSender(
                    "123456:TEST", "1", proxy_url, api_base=api_base, keepalive=keepalive
                )
                try:
                    session = sender.bot.session
                    self.assertEqual(session.api.api_url("TOKEN", "getMe"), f"{host}/botTOKEN/getMe")
                    self.assertEqual(session.proxy, proxy_url)
                    self.assertEqual(session.timeout, 15)
                    self.assertEqual(session._connector_init.get("force_close", False), force_close)
                finally:
                    await sender.close()

    def test_rejects_worker_with_proxy_or_insecure_url(self):
        for settings in (
            {"TELEGRAM_API_BASE": "https://relay.example.test", "TELEGRAM_PROXY": "http://localhost:10809"},
            {"TELEGRAM_API_BASE": "http://relay.example.test"},
            {"TELEGRAM_KEEPALIVE": "invalid"},
        ):
            with self.subTest(settings=settings), patch("app.config.load_env", return_value=settings):
                with self.assertRaises(ConfigError):
                    Config()
