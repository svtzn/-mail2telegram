import asyncio
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from app.database.db import Database
from app.mail.client import MailIMAPClient
from app.mail.listener import IDLEListener
from app.main import Mail2TelegramApp


class DeliveryTest(unittest.IsolatedAsyncioTestCase):
    async def test_reconnect_retry_and_restart(self):
        with TemporaryDirectory() as directory:
            db = Database(str(Path(directory) / "test.db"))
            app = Mail2TelegramApp.__new__(Mail2TelegramApp)
            app.config = SimpleNamespace(send_all_emails=True, retry_delay_seconds=1)
            app.db = db
            client = app.imap_client = MailIMAPClient("test", "test")
            server = Mock()
            server.capabilities.return_value = (b"IDLE",)
            server.folder_status.side_effect = [
                {b"UIDVALIDITY": 42, b"UIDNEXT": 11},
                {b"UIDVALIDITY": 42, b"UIDNEXT": 12},
                {b"UIDVALIDITY": 42, b"UIDNEXT": 12},
                {b"UIDVALIDITY": 42, b"UIDNEXT": 13},
            ]
            server.search.side_effect = [[10, 11], [11], [11, 12]]
            server.idle_check.side_effect = ConnectionResetError()
            server.fetch.return_value = {
                11: {b"BODY[]": b"Subject: A < B\r\n\r\nTest email"}
            }

            def connect():
                client._client = server
                client._connected = True

            client.connect = Mock(side_effect=connect)
            app.idle_listener = IDLEListener(client, "INBOX", db)
            app.telegram_sender = AsyncMock()
            delivered = asyncio.Event()

            async def send(**message):
                self.assertEqual(message["subject"], "A < B")
                self.assertEqual(message["body"], "Test email")
                self.assertEqual(db.get_folder_state("INBOX")["last_uid"], 10)
                if app.telegram_sender.send_email_content.await_count == 1:
                    raise TimeoutError()
                delivered.set()

            app.telegram_sender.send_email_content.side_effect = send
            task = asyncio.create_task(app.run())
            try:
                await asyncio.wait_for(delivered.wait(), 5)
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

            server.idle_done.assert_called_once()
            self.assertEqual(app.telegram_sender.send_email_content.await_count, 2)
            self.assertEqual(db.get_folder_state("INBOX")["last_uid"], 11)
            server.folder_status.side_effect = None
            server.folder_status.return_value = {b"UIDVALIDITY": 42, b"UIDNEXT": 13}
            server.search.side_effect = None
            server.search.return_value = [11, 12]
            after_restart = IDLEListener(client, "INBOX", db)
            self.assertEqual(after_restart.find_pending(), [12])

    def test_legacy_uidnext_migration_is_applied_once(self):
        with TemporaryDirectory() as directory:
            db = Database(str(Path(directory) / "test.db"))
            connection = sqlite3.connect(db.db_path)
            with connection:
                connection.execute(
                    "CREATE TABLE folder_state (folder_name TEXT PRIMARY KEY, "
                    "uidvalidity INTEGER, last_uid INTEGER, updated_at TIMESTAMP)"
                )
                connection.execute("INSERT INTO folder_state VALUES ('INBOX', 42, 100, NULL)")
            connection.close()
            db.initialize()
            db.initialize()
            self.assertEqual(db.get_folder_state("INBOX")["last_uid"], 99)
