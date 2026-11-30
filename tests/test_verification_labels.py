from app.mail.parser import EmailCodeExtractor


def test_hh_html_code_before_label():
    body = (
        "<h1>Код подтверждения</h1>"
        "<p><strong>0427</strong>&nbsp;&mdash; ваш код подтверждения email/входа для hh.ru</p>"
        "<footer>Адрес 125047. © 2000–2026</footer>"
    )
    assert EmailCodeExtractor().extract_code(
        "HeadHunter", "HeadHunter <notifications@hh.ru>",
        [{"content_type": "text/html", "data": body}],
    ) == "0427"


def test_code_after_russian_label():
    assert EmailCodeExtractor().extract_code(
        "Уведомление", "test@example.com",
        [{"content_type": "text/plain", "data": "Ваш код для входа:0427"}],
    ) == "0427"


def test_russian_label_does_not_extract_unrelated_numbers():
    parser = EmailCodeExtractor()
    for body in (
        "Код подтверждения. Номер заказа: 2026",
        "Код подтверждения: 123456789",
        "Код подтверждения: 2026-11-30",
        "11-2026 — ваш код подтверждения",
        "© 2000–2026. Адрес 125047.",
    ):
        assert parser.extract_code(
            "Код подтверждения", "test@example.com",
            [{"content_type": "text/plain", "data": body}],
        ) is None
