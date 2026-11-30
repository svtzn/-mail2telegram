"""
Отправитель сообщений в Telegram через aiogram 3.
Поддерживает асинхронную отправку и обработку ошибок API.
"""
import asyncio
import logging
from typing import Optional

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import PRODUCTION, TelegramAPIServer
from aiogram.enums import ParseMode

logger = logging.getLogger(__name__)


class TelegramSender:
    """
    Отправитель сообщений в Telegram для кодов подтверждения.
    
    Особенности:
    - Асинхронная отправка через aiogram 3
    - Ограничение доступа по TELEGRAM_CHAT_ID
    - Повторная отправка при временных ошибках API
    - Форматирование сообщения с кодом в отдельной строке
    """
    
    MAX_RETRIES = 3
    RETRY_DELAY = 2.0  # seconds
    
    def __init__(
        self, bot_token: str, chat_id: str, proxy: Optional[str] = None, *,
        api_base: str | None = None, keepalive: bool | None = None,
    ):
        """
        Инициализировать отправитель.
        
        Args:
            bot_token: Токен бота от @BotFather
            chat_id: ID чата пользователя (для ограничения доступа)
            proxy: Адрес прокси для Telegram API
        """
        self.bot_token = bot_token
        # Telegram supergroup IDs отрицательные (-100xxxxx), user IDs положительные
        # НЕ убираем минус — он нужен для корректной маршрутизации
        self.chat_id = int(chat_id)
        
        api = TelegramAPIServer.from_base(api_base) if api_base else PRODUCTION
        session = AiohttpSession(proxy=proxy, api=api, timeout=15)
        if keepalive is False or (keepalive is None and api_base):
            # Prevent reuse of connections that may stall after Worker inactivity.
            session._connector_init["force_close"] = True
        self.bot = Bot(token=bot_token, session=session)
        self.allowed_chat_ids = {self.chat_id}
    
    async def send_verification_code(self, code: str, sender_info: dict):
        """
        Отправить код подтверждения в Telegram.
        """
        
        # Проверка доступа по chat_id
        if self.chat_id not in self.allowed_chat_ids:
            logger.error(f"[TELEGRAM] Попытка отправки в запрещённый чат: {self.chat_id}")
            raise ValueError("Разрешён только один чат (TELEGRAM_CHAT_ID)")
        
        # Формирование сообщения
        message = self._format_message(code, sender_info)
        
        try:
            logger.info(f"[TELEGRAM] Sending to Telegram API (chat_id={self.chat_id})...")
            
            result = await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
            
            logger.info(f"[TELEGRAM] SUCCESS! Message sent, message_id={result.message_id}")
            return True
            
        except Exception as e:
            
            # При временных ошибках Telegram API (5xx) пробуем повторную отправку
            if self._is_retryable_error(e):
                retries_left = self.MAX_RETRIES - 1
                while retries_left > 0:
                    logger.warning(f"Повторная попытка отправки ({retries_left} осталось)...")
                    await asyncio.sleep(self.RETRY_DELAY)
                    
                    try:
                        await self.bot.send_message(
                            chat_id=self.chat_id,
                            text=message,
                            parse_mode=ParseMode.HTML,
                            disable_web_page_preview=True,
                        )
                        
                        logger.info("Повторная отправка успешна")
                        return True
                        
                    except Exception:
                        retries_left -= 1
                
                # После исчерпания попыток - возвращаемся с ошибкой
                raise
            
            raise
    
    def _format_message(self, code: str, sender_info: dict) -> str:
        """
        Сформировать текст сообщения для Telegram.
        
        Args:
            code: Код подтверждения
            sender_info: Словарь {from_address, subject, date} и т.д.
            
        Returns:
            Форматированный HTML текст
        """
        # Декодируем отсылку и тему письма (если закодированы)
        from_address = self._decode_display_name(sender_info.get('from', ''))
        subject = self._decode_display_name(sender_info.get('subject', ''))
        
        message_lines = [
            "🔐 <b>Код подтверждения</b>",
            "",
            f"<code>{self._escape_html(str(code))}</code>",
            "",
            "<i>Отправитель:</i> " + (self._escape_html(from_address[:500]) or "Неизвестно"),
        ]
        
        if subject:
            message_lines.append(f"<i>Тема:</i> {self._escape_html(subject[:100])}...")  # Ограничим длину
        
        message = '\n'.join(message_lines)
        
        return message
    
    def _decode_display_name(self, text: str) -> str:
        """Декодировать отображаемое имя/тему (разобрать escaped HTML)."""
        if not text:
            return ""
        
        # Разбор HTML сущностей и escape последовательностей
        decoded = ''
        i = 0
        while i < len(text):
            if text[i:i+4] == '&nbsp;':
                decoded += ' '
                i += 4
            elif text[i:i+6] == '&quot;':
                decoded += '"'
                i += 6
            elif text[i:i+5] == '&lt;':
                decoded += '<'
                i += 5
            elif text[i:i+6] == '&gt;':
                decoded += '>'
                i += 6
            elif text[i:i+5] == '&amp;':
                decoded += '&'
                i += 5
            else:
                decoded += text[i]
                i += 1
        
        return decoded.strip()
    
    def _is_retryable_error(self, error) -> bool:
        """
        Проверить, является ли ошибка временной (попытка повторной отправки).
        
        Args:
            error: Объект исключения
            
        Returns:
            True если это временная ошибка Telegram API
        """
        error_msg = str(error).lower()
        
        # Коды HTTP ошибок Telegram API
        retryable_codes = [
            '502',  # Bad Gateway
            '503',  # Service Unavailable
            '504',  # Gateway Timeout
            'timeout',
            'connection reset',
            'reset by peer',
            'broken pipe',
        ]
        
        for code in retryable_codes:
            if code in error_msg:
                return True
        
        return False
    
    async def send_email_content(
        self,
        subject: str,
        from_address: str,
        body: str,
        date: Optional[str] = None,
    ) -> bool:
        """
        Отправить полное содержание письма в Telegram.

        Args:
            subject: Тема письма
            from_address: Отправитель
            body: Тело письма (text или HTML)
            date: Дата письма

        Returns:
            bool: Успешно отправлено
        """
        # Формирование сообщения
        lines = [
            "✉️ <b>Новое письмо</b>",
            "",
        ]

        if date:
            lines.append(f"<i>Дата:</i> {self._escape_html(date[:100])}")

        lines.append(f"<i>От:</i> {self._escape_html(from_address[:500])}")
        if subject:
            lines.append(f"<i>Тема:</i> {self._escape_html(subject[:200])}")

        lines.append("")
        # Leave space for the headers and keep astral characters within the limit.
        body_budget = 4096 - len("\n".join(lines).encode("utf-16-le")) // 2 - 1
        body = body.encode("utf-16-le")[:body_budget * 2].decode("utf-16-le", errors="ignore")
        if body:
            lines.append("<code>" + self._escape_html(body) + "</code>")

        message = "\n".join(lines)


        await self.bot.send_message(
            chat_id=self.chat_id,
            text=message,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

        logger.info("Письмо успешно отправлено")
        return True

    def _escape_html(self, text: str) -> str:
        """Экранировать HTML-символы для вывода в <code>."""
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&#39;")
        )

    async def close(self):
        """Закрыть соединение с Telegram API."""
        await self.bot.session.close()
