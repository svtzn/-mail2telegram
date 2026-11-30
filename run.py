"""Mail2Telegram command-line entry point."""
import asyncio
import logging
import sys
from pathlib import Path

from app.config import ConfigError, get_config


def main() -> int:
    log_file = Path(__file__).resolve().with_name("mail2telegram.log")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )
    logger = logging.getLogger("mail2telegram")

    try:
        from app.main import Mail2TelegramApp

        config = get_config()
        logging.getLogger().setLevel(config.log_level)
        app = Mail2TelegramApp(config)
        logger.info("Starting Mail2Telegram")
        asyncio.run(app.run())
    except KeyboardInterrupt:
        logger.info("Mail2Telegram stopped")
    except ConfigError as error:
        logger.error("%s", error)
        return 1
    except Exception as error:
        logger.error("Mail2Telegram failed (%s)", type(error).__name__)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
