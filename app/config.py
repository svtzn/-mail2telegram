"""
Конфигурация приложения.
Загрузка настроек из .env файла с безопасным обращением к секретам.
"""
import os
from pathlib import Path
from urllib.parse import urlsplit


class ConfigError(ValueError):
    """Configuration error safe to show without printing setting values."""


def load_env():
    """Загрузить переменные окружения."""
    env_file = Path(__file__).parent.parent / ".env"
    if not env_file.exists():
        # Копирование примера при первом запуске
        example_file = Path(__file__).parent.parent / ".env.example"
        if example_file.exists():
            import shutil
            shutil.copy(example_file, env_file)
    
    from dotenv import load_dotenv
    load_dotenv(env_file)
    
    return dict(os.environ)


class Config:
    """Конфигурация приложения с валидацией."""
    
    def __init__(self):
        env = load_env()
        
        # Mail.ru IMAP settings
        self.mail_username = env.get("MAIL_USERNAME", "").strip()
        self.mail_password = env.get("MAIL_PASSWORD", "").strip()
        
        # Telegram bot settings
        self.telegram_bot_token = env.get("TELEGRAM_BOT_TOKEN", "").strip()
        self.telegram_chat_id = env.get("TELEGRAM_CHAT_ID", "").strip()
        self.telegram_proxy = env.get("TELEGRAM_PROXY", "").strip() or None
        self.telegram_api_base = env.get("TELEGRAM_API_BASE", "").strip() or None
        if self.telegram_api_base and self.telegram_proxy:
            raise ConfigError("Для Worker очистите TELEGRAM_PROXY, для прокси очистите TELEGRAM_API_BASE.")
        if self.telegram_api_base:
            try:
                url = urlsplit(self.telegram_api_base)
                url.port
                valid_url = (
                    url.scheme == "https" and url.hostname and url.username is None
                    and not url.query and not url.fragment
                    and not any(char.isspace() or char in "{}" for char in self.telegram_api_base)
                )
            except ValueError:
                valid_url = False
            if not valid_url:
                raise ConfigError("TELEGRAM_API_BASE должен быть HTTPS-адресом без учётных данных, параметров и фрагмента.")

        keepalive = env.get("TELEGRAM_KEEPALIVE", "").strip().lower()
        if keepalive not in ("", "true", "false"):
            raise ConfigError("TELEGRAM_KEEPALIVE должен быть пустым, true или false.")
        self.telegram_keepalive = {"": None, "true": True, "false": False}[keepalive]
        
        # Mode: send all emails (not just codes)
        self.send_all_emails = env.get("SEND_ALL_EMAILS", "false").lower() == "true"
        
        self.log_level = env.get("LOG_LEVEL", "INFO").strip().upper()
        try:
            self.retry_delay_seconds = float(env.get("RETRY_DELAY_SECONDS", "5"))
        except ValueError:
            self.retry_delay_seconds = 5.0

        # Validate required settings
        self._validate()
    
    def _validate(self):
        """Валидация обязательных настроек."""
        missing = []
        if not self.mail_username:
            missing.append("MAIL_USERNAME")
        if not self.mail_password:
            missing.append("MAIL_PASSWORD")
        if not self.telegram_bot_token:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not self.telegram_chat_id:
            missing.append("TELEGRAM_CHAT_ID")
        
        if missing:
            raise ValueError(f"Необходимо настроить следующие параметры:\n  - " + "\n  - ".join(missing))


def get_config() -> Config:
    """Получить конфигурацию приложения."""
    return Config()
