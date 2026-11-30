"""IMAP monitoring operations, called serially by the application worker."""
import logging

from app.database.db import Database
from app.mail.client import MailIMAPClient

logger = logging.getLogger(__name__)


class IDLEListener:
    def __init__(self, imap_client: MailIMAPClient, folder_name: str, db: Database):
        self.client = imap_client
        self.folder = folder_name
        self.db = db
        self.uidvalidity = None
        self.supports_idle = False

    def find_pending(self):
        """Reconcile the selected mailbox against the durable checkpoint."""
        if not self.client.is_connected:
            self.client.connect()
            _, self.supports_idle = self.client.check_idle_support()
            self.client.select_folder(self.folder)
            logger.info("IMAP monitoring active for %s (IDLE=%s)", self.folder, self.supports_idle)

        status = self.client.get_mailbox_status(self.folder)
        self.uidvalidity = status[b"uidvalidity"]
        state = self.db.get_folder_state(self.folder)
        if state is None or state["uidvalidity"] != self.uidvalidity:
            last_uid = status[b"uidnext"] - 1
            self.acknowledge(last_uid)
            logger.info("Initialized mailbox checkpoint at UID %d", last_uid)
        else:
            last_uid = state["last_uid"]

        if status[b"uidnext"] <= last_uid + 1:
            return []
        return self.client.search(None, after_uid=last_uid)

    def wait_for_change(self):
        """Wait for a notification, leaving IDLE before any other command."""
        self.client.idle()
        try:
            self.client.idle_check(timeout=10)
        finally:
            self.client.idle_done()

    def fetch(self, uid):
        return self.client.fetch_message(uid, None)

    def acknowledge(self, uid):
        self.db.set_folder_state(self.folder, self.uidvalidity, uid)
