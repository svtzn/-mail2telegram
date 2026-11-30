"""
Парсер электронных писем для извлечения кодов подтверждения.
Поддерживает HTML и plain text форматы с комбинированной фильтрацией.
"""
import re
import html
import logging
from typing import Optional, Tuple, List

logger = logging.getLogger(__name__)


class EmailCodeExtractor:
    """
    Извлекает коды подтверждения из писем Mail.ru.
    
    Использует комбинированную фильтрацию:
    - Анализ темы письма
    - Анализ отправителя
    - Поиск характерных слов в содержимом
    - Поиск числовых кодов в контексте
    
    Не считывает произвольные числа, только те что соответствуют паттерну кода подтверждения.
    """
    
    # Явные метки принимаются и в письмах с нейтральной темой.
    _RU_CODE_LABEL = (
        r"(?:код\s+(?:подтверждения|(?:для\s+)?входа|верификации)|входной\s+код)"
    )
    _CODE_NUMBER = r"(?<![\w./+\-])[0-9]{4,8}(?!\w|[./,\-][0-9])"
    _BOUNDED_NUMBER = re.compile(_CODE_NUMBER)
    _EXPLICIT_CODE = re.compile(
        rf"(?P<before>{_CODE_NUMBER})\s*[—–-]\s*(?:ваш\s+)?\b{_RU_CODE_LABEL}\b"
        rf"|\b{_RU_CODE_LABEL}\b(?:\s*[:—–-]\s*|\s+)(?P<after>{_CODE_NUMBER})",
        re.IGNORECASE,
    )

    # Паттерны для поиска кодов подтверждения (числа длиной 4-8 цифр)
    CODE_PATTERNS = [
        r'[Cc]ode[:\s]*(?:один\s+)?(?:["\']?)?(\d{4,8})(?:["\']?)',  # Code: XXXXXX / Code один / Code"XXXXXX"
        r'(?:verification\s*)?[Cc]ode[:\s]+(?:один\s+)?(\d{4,8})',  # verification code: XXXXXX / код один  
        r'[Cc]ode[:\s]*"(?P<quote>["\'])(\d{4,8})(?P<quote_end>[\'"]?)',  # Code:"XXXXXX" или Code:'XXXXXX'
        r'[Oo][Tt][Pp][:.\s]+(\d{4,8})',  # OTP: XXXXXX / OTP: XXXXXX
        r'(?:Your\s+)?code[:\s]*(?:(?:один\s+)?(?:["\']?)?)?(?P<quote>["\']?)?(\d{4,8})(?:["\']?)',  # your code is: XXXXXX или "XXXXXX"
        r'[Cc]ode[:\s]*(")(\d{4,8})' + r'"|([\'"])(\d{4,8})[\'"]',  # Code: "XXXXXX" или Code:'XXXXXX'
        r'(?:your\s+)?verification\s+code(?:\s+is)?[:\s]+(\d{4,8})',  # verification code is: XXXXXX (в тексте)
    ]
    
    # Словари ключевых слов для подтверждения релевантности
    RU_KEYWORDS = {
        'verification': ['подтверждение', 'код подтверждения', 'код входа', 'входной код'],
        'login': ['вход', 'логин', 'авторизация'],
        'account': ['аккаунт', 'учётная запись'],
        'confirm': ['подтвердить', 'подтверждаю', 'утверждаю'],
    }
    
    EN_KEYWORDS = {
        'verification': ['verification', 'verify', 'confirmation', 'confirm'],
        'login': ['login', 'log in', 'sign in'],
        'account': ['account', 'user account'],
        'password': ['password', 'passwd'],
        'security': ['security', 'secure'],
    }
    
    # Слова-маркеры, указывающие на ложные срабатывания (номера телефонов, даты и т.д.)
    REDACT_WORDS = {
        'телефон': True,
        'номер': True,
        'заказ': True,
        'дата': True,
        'время': True,
        'стоимость': True,
        'цена': True,
        'баланс': True,
        'оплата': True,
        'договор': True,
        'счет': True,
    }
    
    def __init__(self):
        """Инициализировать парсер."""
        # Компилированные регулярки
        self.compiled_patterns = [re.compile(p) for p in self.CODE_PATTERNS]
        
        # Словари ключевых слов (преобразованы к нижнему регистру)
        self.ru_keywords_lower = {k.lower(): v for k, v in self.RU_KEYWORDS.items()}
        self.en_keywords_lower = {k.lower(): v for k, v in self.EN_KEYWORDS.items()}
    
    def extract_code(self, subject: str, from_address: str, body_parts: List[dict]) -> Optional[str]:
        """
        Извлечь код подтверждения из письма.
        
        Args:
            subject: Тема письма
            from_address: Адрес отправителя
            body_parts: Список частей тела письма с типом контента и данными
            
        Returns:
            Найденный код или None если кода не найдено
        """
        # Формируем контент для анализа
        all_text = self._combine_content(body_parts)
        explicit_code = self._EXPLICIT_CODE.search(all_text)
        if explicit_code:
            return explicit_code.group("before") or explicit_code.group("after")
        
        # Фильтр релевантности (пропускаем, если нет данных о письме)
        if subject and from_address:
            topic_relevant, reason = self._check_topic(subject, from_address)
            
            if not topic_relevant:
                logger.debug(f"Письмо не релевантно: {reason}")
                return None
        
        # Ищем коды в тексте
        extracted_codes = self._extract_codes(all_text)
        
        if not extracted_codes:
            logger.debug(f"Коды не найдены в теле письма")
            return None
        
        for candidate in extracted_codes:
            code, _ = self._validate_code(candidate)
            if code is not None:
                return code
        return None

    def _combine_content(self, body_parts: List[dict]) -> str:
        """Соединить все части тела письма в один текст."""
        parts_text = []
        
        for part in body_parts:
            content_type = part.get('content_type', '')
            data = part.get('data', '')
            
            # Разделяем HTML и plain text
            if 'text/html' in content_type.lower():
                html_text = self._sanitize_html(data)
                parts_text.append(html_text)
            elif 'text/plain' in content_type.lower() or not content_type:
                # Декодируем байты в строку
                if isinstance(data, bytes):
                    for enc in ['utf-8', 'koi8-r', 'cp1251', 'latin-1']:
                        try:
                            data = data.decode(enc)
                            break
                        except (UnicodeDecodeError, AttributeError):
                            continue
                    else:
                        data = data.decode('utf-8', errors='replace')
                parts_text.append(str(data))
        
        # Объединяем текст, заменяя переносы строк
        combined = '\n'.join(parts_text)
        
        return combined
    
    def _sanitize_html(self, html) -> str:
        """Очистить HTML от стилей и скриптов, оставя только текст."""
        import html as html_module
        
        # Декодируем байты в строку
        if isinstance(html, bytes):
            # Сначала проверяем UTF-8 (Mail.ru HTML часто в UTF-8)
            try:
                html = html.decode('utf-8')
            except UnicodeDecodeError:
                # Если не UTF-8, пробуем KOI8-R, cp1251
                for enc in ['koi8-r', 'cp1251', 'latin-1']:
                    try:
                        html = html.decode(enc)
                        break
                    except (UnicodeDecodeError, AttributeError):
                        continue
                else:
                    html = html.decode('utf-8', errors='replace')
        
        # Убираем теги script и style
        clean_html = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.IGNORECASE | re.DOTALL)
        clean_html = re.sub(r'<style[^>]*>.*?</style>', '', clean_html, flags=re.IGNORECASE | re.DOTALL)
        
        # Убираем стили из тегов
        clean_html = re.sub(r'style\s*=\s*["\'][^"\']*["\']', '', clean_html)
        
        # Заменяем теги на пробелы
        clean_html = re.sub(r'<[^>]+>', ' ', clean_html)
        
        # Декодируем HTML сущности
        clean_html = html_module.unescape(clean_html)
        
        return clean_html.strip()
    
    def _check_topic(self, subject: str, from_address: str) -> Tuple[bool, str]:
        """
        Проверить релевантность письма по теме и отправителю.
        
        Returns:
            (is_relevant, reason) - флаг релевантности и причина отказа
        """
        if not subject and not from_address:
            return True, ""  # Если нет данных - пропускаем
        
        # Проверка темы
        subject_lower = subject.lower()
        
        topic_keywords = set()
        for keyword_group in self.ru_keywords_lower.values():
            topic_keywords.update(keyword_group)
        
        for keywords in self.en_keywords_lower.values():
            topic_keywords.update(keywords)
        
        for keyword in topic_keywords:
            if keyword in subject_lower:
                return True, f"Ключевое слово в теме: {keyword}"
        
        # Проверка отправителя (если есть узнаваемые домены)
        from_domain = self._extract_domain(from_address)
        
        if not from_domain:
            return False, "Неизвестный отправитель"
        
        # Проверки на типичных отправителей сервисов подтверждения
        known_verification_domains = {
            'ya.ru': True,  # Яндекс
            'mail.ru': True,  # Mail.ru (для своих сервисов)
            'yandex.ru': True,
            'google.com': True,  # Google
            'telegram.org': True,
            'vk.com': True,
            'vk.net': True,
            't.me': True,
            'app.mail.ru': True,
            'login.mail.ru': True,
            'mcs.mail.ru': True,
        }
        
        if from_domain in known_verification_domains:
            return True, f"Известный отправитель: {from_domain}"
        
        # Если тема не релевантна и отправитель неизвестный - возвращаем отказ
        return False, "Тема письма не соответствует критериям подтверждения"
    
    def _extract_domain(self, email: str) -> Optional[str]:
        """Извлечь домен из адреса электронной почты."""
        match = re.search(r'@([^@\s]+)', email)
        if match:
            return match.group(1).lower()
        return None
    
    def _extract_codes(self, text: str) -> List[Tuple[str, int, str]]:
        """
        Извлечь потенциальные коды из текста.
        
        Returns:
            Список кортежей (код, позиция, контекст) или пустой список
        """
        codes = []
        
        for pattern in self.compiled_patterns:
            matches = pattern.finditer(text)
            for match in matches:
                for group, code in enumerate(match.groups(), start=1):
                    if code is None or not re.fullmatch(r"[0-9]{4,8}", code):
                        continue
                    start, end = match.span(group)
                    number = self._BOUNDED_NUMBER.match(text, start)
                    if number is None or number.end() != end:
                        break
                    context_start = max(0, match.start() - 50)
                    context = text[context_start:match.end() + 50]
                    codes.append((code, start - context_start, context))
                    break

        return codes
    
    def _validate_code(self, candidate_code: Tuple[str, int, str]) -> Tuple[Optional[str], Optional[str]]:
        """
        Проверить найденный код на корректность.
        
        Args:
            candidate_code: Кортеж (код, позиция, контекст)
            
        Returns:
            (valid_code, reason) - валидный код или None и причина отказа
        """
        code, position, context = candidate_code
        context_lower = context.lower()
        
        # Проверка 1: Контекст должен содержать слова подтверждения
        has_verification_context = False
        
        for keyword_group in self.ru_keywords_lower.values():
            if any(kw in context_lower for kw in keyword_group):
                has_verification_context = True
                break
        
        for keywords in self.en_keywords_lower.values():
            if any(kw in context_lower for kw in keywords):
                has_verification_context = True
                break
        
        # Если контекст содержит слова подтверждения - принимаем код
        if has_verification_context:
            return code, None
        
        # Проверка 2: Код должен быть изолирован (не часть длинной последовательности цифр)
        
        before_text = context[max(0, position - len(code) - 10):position].strip()
        after_text = context[position + len(code):position + len(code) + 50].strip()
        
        # Если код окружён пробелами или знаками препинания - это хорошо
        if before_text and not re.match(r'^[\s\-:,.!?]+\s*$', before_text):
            return None, "Код не изолирован (вероятно часть другого числа)"
        
        if after_text and not re.match(r'^[\s\-:,.!?]+\s*$', after_text[:10]):
            return None, "Код не изолирован (после него другие цифры или текст)"
        
        # Проверка 3: Не должен быть частью URL или email
        if re.search(r'(http|https|mailto)://', context_lower):
            url_match = re.search(r'([A-Za-z0-9\-_]+)\.([A-Za-z]{2,})', context)
            if url_match and code == url_match.group(1):
                return None, "Код является частью URL"
        
        # Проверка 4: Не должен быть частью номера телефона или даты
        is_false_positive = self._check_false_positive(context_lower)
        
        if is_false_positive:
            return None, "Код является частью другого текста (телефон, дата и т.д.)"
        
        # Код прошёл все проверки
        logger.debug(f"✓ Код изолирован и не является ложным срабатыванием")
        return code, None
    
    def _check_false_positive(self, text: str) -> bool:
        """
        Проверить, не является ли найденное число ложным срабатыванием.
        
        Args:
            text: Текст контекста вокруг числа
            
        Returns:
            True если это ложное срабатывание, False иначе
        """
        # Ищем паттерны, указывающие на ложные срабатывания
        patterns_to_exclude = [
            r'[Тt]елефон[оо]?:\s*(\d{10,})',  # Телефон: 1234567890
            r'[Нn]омер[оо][Дd]:?\s*(\d{10,})',  # Номер: 1234567890
            r'(\d{2}[\.\/-]\d{2}[\.\/-]\d{2,4})',  # Дата
            r'[Бб][Аa]лаанс:\s*(\d+)',  # Баланс: 123456
            r'[Цц]енa/стоимост[ьь]:?\s*(\d+)',  # Цена/стоимость: 12345
            r'[Оo][Пp][Аa]тa:\s*(\d+\.?\d*)',  # Оплата: 123.45
            r'[Кк][Оo][Дд]\s*\[(\d+)\]',  # Код [123] (референс-код)
        ]
        
        for pattern in patterns_to_exclude:
            if re.search(pattern, text, re.IGNORECASE):
                return True
        
        return False
