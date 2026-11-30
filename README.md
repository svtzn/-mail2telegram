# Mail2Telegram

Пересылает новые письма из `INBOX` Mail.ru в Telegram. По умолчанию отправляет найденные коды подтверждения. При `SEND_ALL_EMAILS=true` отправляет тему, отправителя и текст каждого письма. Длинные письма сокращаются до размера сообщения Telegram.

## Быстрый старт

В папке проекта создай виртуальное окружение на Python 3.12 или новее и установи зависимости:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Если `.env` уже существует, команда сохранит его. В Linux команды эквивалентны `python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt` и `cp -n .env.example .env`.

Заполни в `.env` четыре обязательных поля:

| Поле | Что указать |
| --- | --- |
| `MAIL_USERNAME` | Полный адрес ящика Mail.ru |
| `MAIL_PASSWORD` | Пароль приложения Mail.ru для доступа по IMAP |
| `TELEGRAM_BOT_TOKEN` | Токен, выданный ботом @BotFather |
| `TELEGRAM_CHAT_ID` | ID чата, куда доставлять письма |

Для личного чата сначала открой своего бота и нажми **Start**. Для группы добавь бота и проверь, что он может писать в неё. Храни `.env` локально, поскольку в нём находятся пароль и токен.

### Подключение к Telegram

| Маршрут | Настройки в `.env` |
| --- | --- |
| Прямое подключение | Оставь `TELEGRAM_PROXY` и `TELEGRAM_API_BASE` пустыми |
| HTTP-прокси | Укажи `TELEGRAM_PROXY=http://127.0.0.1:10809` с адресом своего прокси |
| Cloudflare Worker | Укажи `TELEGRAM_API_BASE=https://твой-worker.workers.dev` |

Выбери один маршрут. Прокси и Worker влияют только на Telegram, Mail.ru подключается напрямую. Worker должен обслуживать пути Bot API вида `/bot<токен>/sendMessage`. Используй свой доверенный Worker, поскольку через него проходит токен и текст сообщения. Оставь `TELEGRAM_KEEPALIVE` пустым для автоматического режима. Через Worker тогда открывается новое соединение на каждый запрос. Таймаут Telegram — 15 секунд.

### Запуск и пробное письмо

```powershell
.\.venv\Scripts\python.exe run.py
```

В Linux запусти `.venv/bin/python run.py`. Когда в журнале появится `IMAP monitoring active`, запроси новый код подтверждения или отправь себе обычное письмо, если включён `SEND_ALL_EMAILS=true`. Для остановки нажми **Ctrl+C**.

## Доставка и журнал

Приложение реагирует на уведомления IMAP IDLE и сверяет список писем при таймауте. При первом подключении к ящику приложение запоминает текущую границу UID. После перезапуска оно продолжает с позиции, сохранённой в `mail2telegram.db`.

Доставка идёт по порядку. При ошибке отправка повторяется с интервалом `RETRY_DELAY_SECONDS`, а следующие письма ждут. Если Telegram принял сообщение, но процесс завершился до записи UID в SQLite, письмо может прийти повторно.

Журнал пишется в консоль и `mail2telegram.log`. Уровень журнала задаётся через `LOG_LEVEL`. Если в журнале видно чтение UID, а затем `TelegramNetworkError`, проверь подключение к Telegram API и доступность прокси.

## Проверки

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest tests
```

Тесты проверяют парсинг, переподключение, восстановление SQLite, повтор доставки и конфигурацию всех трёх маршрутов Telegram на подставных данных.
