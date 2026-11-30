"""
Main module for forwarding confirmation codes from Mail.ru to Telegram.

Architecture:
- IMAP Listener (in separate thread) tracks new emails via IDLE
- Email Parser extracts confirmation codes
- Database stores email processing state
- Telegram Sender forwards found codes

Runs continuously in background mode with automatic recovery after failures.
"""
import asyncio
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from imapclient.exceptions import IMAPClientError as LibraryIMAPError

from app.config import Config, get_config
from app.database.db import Database
from app.mail.client import IMAPClientError, MailIMAPClient
from app.mail.listener import IDLEListener
from app.telegram.sender import TelegramSender

logger = logging.getLogger(__name__)


class Mail2TelegramApp:
    """
    Основное приложение для пересылки кодов подтверждения из Mail.ru в Telegram.
    """
    
    def __init__(self, config: Config | None = None):
        self.config = config if config is not None else get_config()
        self.db = Database(str(Path(__file__).resolve().parents[1] / "mail2telegram.db"))
        self.imap_client = MailIMAPClient(
            username=self.config.mail_username,
            password=self.config.mail_password,
        )
        self.idle_listener = IDLEListener(self.imap_client, "INBOX", self.db)
        self.telegram_sender = TelegramSender(
            bot_token=self.config.telegram_bot_token,
            chat_id=self.config.telegram_chat_id,
            proxy=self.config.telegram_proxy,
            api_base=self.config.telegram_api_base,
            keepalive=self.config.telegram_keepalive,
        )

    async def _deliver(self, message):
        body_parts = self._parse_body_parts(message["body_raw"])
        if self.config.send_all_emails:
            await self._handle_all_email(message, body_parts)
        else:
            await self._handle_code_email(message, body_parts)

    def _parse_body_parts(self, body_raw: bytes) -> list:
        """Parse raw email body into parts (handles multipart/alternative, multipart/mixed)."""
        import email
        from email import policy
        
        if not body_raw:
            return []
        
        try:
            msg = email.message_from_bytes(body_raw, policy=policy.default)
        except Exception:
            return []
        
        parts = []
        
        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                if part.get_content_disposition() == "attachment" or content_type not in (
                    "text/plain", "text/html"
                ):
                    continue
                charset = part.get_content_charset('utf-8')
                payload = part.get_payload(decode=True)
                if payload:
                    try:
                        text = payload.decode(charset or 'utf-8', errors='replace')
                    except Exception:
                        text = payload.decode('utf-8', errors='replace')
                    parts.append({
                        'content_type': content_type,
                        'charset': charset,
                        'data': text,
                    })
        else:
            content_type = msg.get_content_type()
            charset = msg.get_content_charset('utf-8')
            payload = msg.get_payload(decode=True)
            if payload:
                try:
                    text = payload.decode(charset or 'utf-8', errors='replace')
                except Exception:
                    text = payload.decode('utf-8', errors='replace')
                parts.append({
                    'content_type': content_type,
                    'charset': charset,
                    'data': text,
                })
        
        return parts
    
    async def _handle_code_email(self, message, body_parts):
        from app.mail.parser import EmailCodeExtractor

        parser = EmailCodeExtractor()
        for content_type in ("text/html", "text/plain"):
            for part in reversed(body_parts):
                if part["content_type"] != content_type:
                    continue
                code = parser.extract_code(message["subject"], message["from"], [part])
                if code:
                    await self.telegram_sender.send_verification_code(
                        code, {"from": message["from"], "subject": message["subject"]}
                    )
                    return
        logger.info("No verification code found for UID %s", message["uid"])

    async def _handle_all_email(self, message, body_parts):
        # Get plain text body
        body_text = ""
        for part in body_parts:
            if part['content_type'] == 'text/plain':
                body_text = part['data']
                break
        
        if not body_text:
            for part in body_parts:
                if part['content_type'] == 'text/html':
                    body_text = self._html_to_text(part['data'])
                    break
        
        await self.telegram_sender.send_email_content(
            subject=message["subject"],
            from_address=message["from"],
            body=body_text,
            date=message["date"],
        )

    def _html_to_text(self, html: str) -> str:
        """Minimal HTML to text conversion."""
        text = re.sub(r'<[^>]+>', ' ', html)
        text = text.replace('&nbsp;', ' ')
        text = text.replace('&amp;', '&')
        text = text.replace('&lt;', '<')
        text = text.replace('&gt;', '>')
        text = text.replace('&quot;', '"')
        text = re.sub(r'\s+', ' ', text).strip()
        return text
    
    async def run(self):
        """Monitor INBOX and advance its checkpoint after each completed delivery."""
        loop = asyncio.get_running_loop()
        retry_delay = max(1.0, self.config.retry_delay_seconds)
        reconnect_delay = retry_delay
        self.db.initialize()

        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="imap") as worker:
            try:
                while True:
                    try:
                        pending = await loop.run_in_executor(worker, self.idle_listener.find_pending)
                        if not pending:
                            if self.idle_listener.supports_idle:
                                await loop.run_in_executor(worker, self.idle_listener.wait_for_change)
                            else:
                                await asyncio.sleep(10)
                        reconnect_delay = retry_delay

                        for uid in pending:
                            message = await loop.run_in_executor(worker, self.idle_listener.fetch, uid)
                            if message is not None:
                                logger.info("Read email UID %s", uid)
                                try:
                                    await self._deliver(message)
                                except Exception as error:
                                    delay = max(retry_delay, getattr(error, "retry_after", 0))
                                    logger.error(
                                        "Delivery failed for UID %s (%s), retry in %.1fs",
                                        uid, type(error).__name__, delay,
                                    )
                                    await asyncio.sleep(delay)
                                    break
                            else:
                                logger.info("Email UID %s disappeared from INBOX", uid)
                            self.idle_listener.acknowledge(uid)
                    except (OSError, RuntimeError, ValueError, IMAPClientError, LibraryIMAPError) as error:
                        logger.warning("IMAP monitoring interrupted (%s), retry in %.1fs",
                                       type(error).__name__, reconnect_delay)
                        await loop.run_in_executor(worker, self.imap_client.disconnect)
                        await asyncio.sleep(reconnect_delay)
                        reconnect_delay = min(60.0, reconnect_delay * 2)
            finally:
                try:
                    await loop.run_in_executor(worker, self.imap_client.disconnect)
                finally:
                    await self.telegram_sender.close()
