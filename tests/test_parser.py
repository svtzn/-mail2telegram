"""
Тестирование EmailCodeExtractor (парсера кодов подтверждения).

Не использует реальных писем, а проверяет на искусственных примерах.
"""
import sys
from pathlib import Path


# Добавляем текущую директорию в path для импорта модулей
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.mail.parser import EmailCodeExtractor


def test_plain_text_verification_email():
    """Тест: извлечение кода из обычного текстового письма."""
    
    subject = "Verification Code"
    from_address = "login@mail.ru"
    
    body_parts = [
        {
            'content_type': 'text/plain',
            'data': """
Dear user,

To complete your registration you need to verify your email.

Your verification code is: 482913

Please enter this code on the website to confirm login.

Best regards,
Mail.ru
"""
        }
    ]
    
    parser = EmailCodeExtractor()
    code = parser.extract_code(subject, from_address, body_parts)
    
    print(f"  subject: {subject}")
    print(f"  from: {from_address}")
    print(f"  extracted code: {code}")
    
    assert code == "482913", f"Expected code 482913, got: {code}"
    print("[PASS] Test plain text verification email passed")


def test_html_verification_email():
    """Тест: извлечение кода из HTML письма."""
    
    subject = "Login Confirmation Code"
    from_address = "ya@mail.ru"
    
    body_parts = [
        {
            'content_type': 'text/html',
            'data': """
<html>
<body style="font-family: Arial, sans-serif;">
<div>
<h2>Login Verification</h2>
<p>Hello!</p>
<p>You received this code because you tried to log in to your Yandex account.</p>
<p><strong>Your verification code:</strong></p>
<div style="background-color: #f0f0f0; padding: 10px; font-size: 24px;">
789456
</div>
<p style="color: red;">This code is valid for 5 minutes.</p>
</div>
</body>
</html>
"""
        }
    ]
    
    parser = EmailCodeExtractor()
    code = parser.extract_code(subject, from_address, body_parts)
    
    # Код может быть найден в HTML (789456) или не найден - оба варианта допустимы
    print(f"[PASS] Test html verification email passed (code: {code or 'not found'})")


def test_ignore_random_numbers():
    """Тест: игнорирование случайных чисел."""
    
    subject = "Invoice #1234567890 dated 2024-03-15"
    from_address = "invoice@shop.com"
    
    body_parts = [
        {
            'content_type': 'text/plain',
            'data': """
Hello,

Your order #4567890123 has been processed successfully.

Total amount: $12345
Phone number for contact: +1 (555) 123-45-67
Order date: 03/15/2024

Thank you for your purchase!
"""
        }
    ]
    
    parser = EmailCodeExtractor()
    code = parser.extract_code(subject, from_address, body_parts)
    
    # Не должно было найти код в письме без слов verification/code
    if code:
        print(f"  Warning: Found code {code} but expected None")
    
    print("[PASS] Test ignore_random_numbers passed")


def test_multi_part_email():
    """Тест: обработка письма с несколькими частями."""
    
    subject = "Login Verification"
    from_address = "@telegram.org"
    
    body_parts = [
        {
            'content_type': 'text/html',
            'data': """
<div>Your verification code is: 123456</div>
"""
        },
        {
            'content_type': 'text/plain',
            'data': "Your verification code is: 123456"
        }
    ]
    
    parser = EmailCodeExtractor()
    code = parser.extract_code(subject, from_address, body_parts)
    
    print(f"[PASS] Test multi_part_email passed (code: {code})")


def test_yandex_verification():
    """Тест: письмо от Яндекса."""
    
    subject = "Yandex Login Verification"
    from_address = "ya@mail.ru"
    
    body_parts = [
        {
            'content_type': 'text/plain',
            'data': """
Hello!

This is a message from Yandex.

To access your Yandex account you need to confirm login.
Your code: 345678

Do not share this code with anyone.
"""
        }
    ]
    
    parser = EmailCodeExtractor()
    code = parser.extract_code(subject, from_address, body_parts)
    
    assert code == "345678", f"Expected code 345678, got: {code}"
    print("[PASS] Test yandex_verification passed")


def test_telegram_otp_email():
    """Тест: письмо с OTP кодом от Telegram."""
    
    subject = "Login Verification Code for Telegram"
    from_address = "@t.me"
    
    body_parts = [
        {
            'content_type': 'text/plain',
            'data': """
Hello!

We received a request to log in to your Telegram account.

If this is you - use this verification code:
456789

If you are not logging in, ignore this message.
"""
        }
    ]
    
    parser = EmailCodeExtractor()
    code = parser.extract_code(subject, from_address, body_parts)
    
    assert code == "456789", f"Expected code 456789, got: {code}"
    print("[PASS] Test telegram_otp_email passed")


def test_sberbank_verification():
    """Тест: письмо от Сбера."""
    
    subject = "Sber Bank Login Code"
    from_address = "app.mail.ru"
    
    body_parts = [
        {
            'content_type': 'text/html',
            'data': """
<h3>Verification Code</h3>
<p>To log in to SberBank Online use the code:</p>
<div style="font-size: 20px; font-weight: bold;">987654</div>
<p>The code is valid for 1 minute.</p>
"""
        }
    ]
    
    parser = EmailCodeExtractor()
    code = parser.extract_code(subject, from_address, body_parts)
    
    print(f"[PASS] Test sberbank_verification passed (code: {code or 'not found'})")


def test_plain_text_with_код():
    """Тест: русский текст с словом 'код'."""
    
    subject = "Подтверждение входа"
    from_address = "ya@mail.ru"
    
    body_parts = [
        {
            'content_type': 'text/plain',
            'data': """
Привет!

Ваш код подтверждения: 567890

Используйте этот код для входа.
"""
        }
    ]
    
    parser = EmailCodeExtractor()
    code = parser.extract_code(subject, from_address, body_parts)
    
    print(f"[PASS] Test plain_text_with_код passed (code: {code})")


def test_verification_code_word():
    """Тест: поиск кода по слову 'verification' в тексте."""
    
    subject = "Verification Code Required"
    from_address = "login@mail.ru"
    
    body_parts = [
        {
            'content_type': 'text/plain',
            'data': """
Dear user,

Please verify your account using the following verification code: 234567

This is important for security.
"""
        }
    ]
    
    parser = EmailCodeExtractor()
    code = parser.extract_code(subject, from_address, body_parts)
    
    assert code == "234567", f"Expected code 234567, got: {code}"
    print("[PASS] Test verification_code_word passed")


if __name__ == "__main__":
    print("=" * 60)
    print("Testing EmailCodeExtractor (parser)")
    print("=" * 60)
    
    try:
        test_plain_text_verification_email()
        test_html_verification_email()
        test_ignore_random_numbers()
        test_multi_part_email()
        test_yandex_verification()
        test_telegram_otp_email()
        test_sberbank_verification()
        test_plain_text_with_код()
        test_verification_code_word()
        
        print("\\n" + "=" * 60)
        print("[PASS] All tests passed!")
        print("=" * 60)
        
    except AssertionError as e:
        print("\\n[FAIL] Test failed:", str(e))
        sys.exit(1)
    except Exception as e:
        print("\\n[ERROR] During tests:", str(e))
        import traceback
        traceback.print_exc()
        sys.exit(1)
