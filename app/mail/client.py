"""
IMAP client for Mail.ru via SSL/TLS.
Supports IMAP IDLE and automatic reconnection.
"""
import logging
from email import policy
from email.parser import BytesHeaderParser
from typing import Any, Optional, Tuple

import imapclient
from imapclient.exceptions import IMAPClientError as LibraryIMAPError


class IMAPClientError(Exception):
    """Error connecting to IMAP server."""
    pass


logger = logging.getLogger(__name__)


class MailIMAPClient:
    """
    IMAP client for Mail.ru.
    
    Features:
    - SSL/TLS support (port 993)
    - Automatic reconnection on disconnect
    - IMAP IDLE support for real-time email detection
    - UID-based message tracking
    """
    
    DEFAULT_SERVER = "imap.mail.ru"
    DEFAULT_PORT = 993
    
    def __init__(self, username: str, password: str, server: str = None, port: int = None):
        self.username = username
        self.password = password
        self.server = server or self.DEFAULT_SERVER
        self.port = port or self.DEFAULT_PORT
        
        self._client: Optional[imapclient.IMAPClient] = None
        self._connected = False
    
    def connect(self):
        """Connect to IMAP server."""
        try:
            self._client = imapclient.IMAPClient(
                host=self.server,
                port=self.port,
                ssl=True,
                timeout=15,
            )
            self._client.login(self.username, self.password)
            self._connected = True
            logger.info(f"Connected to {self.server}:{self.port}")
            return self._client
        except LibraryIMAPError as e:
            error_msg = str(e).lower()
            logger.error("IMAP connection error (%s)", type(e).__name__)
            if "authentication failed" in error_msg or "not authorized" in error_msg:
                raise IMAPClientError("Invalid credentials. Check email and external app password.")
            elif "connection refused" in error_msg or "timed out" in error_msg:
                raise IMAPClientError("Cannot connect to server. Check network or security settings.")
            raise
    
    def disconnect(self):
        """Disconnect from server."""
        try:
            if self._client is not None:
                self._client.shutdown()
        except OSError:
            logger.debug("IMAP socket was already closed")
        finally:
            self._client = None
            self._connected = False

    @property
    def is_connected(self) -> bool:
        """Check if connected."""
        return self._connected and self._client is not None
    
    def select_folder(self, folder_name: str):
        """Select a folder for operations."""
        if not self.is_connected:
            raise IMAPClientError("No IMAP connection")
        try:
            self._client.select_folder(folder_name, readonly=True)
            logger.debug(f"Selected folder: {folder_name}")
            return True
        except LibraryIMAPError as e:
            raise IMAPClientError(f"Error selecting folder '{folder_name}': {e}")
    
    def check_idle_support(self) -> tuple:
        """Check if server supports IMAP IDLE via CAPABILITY."""
        if not self.is_connected:
            raise IMAPClientError("No IMAP connection")
        try:
            capabilities = self._client.capabilities()
            return capabilities, b"IDLE" in capabilities
        except Exception as e:
            raise IMAPClientError(f"Failed to get capabilities: {e}")
    
    def get_mailbox_status(self, folder_name: str = "INBOX") -> dict:
        """Return normalized UID metadata, propagating IMAP errors."""
        status = self._client.folder_status(folder_name, [b"UIDNEXT", b"UIDVALIDITY"])
        return {
            b"uidvalidity": status[b"UIDVALIDITY"],
            b"uidnext": status[b"UIDNEXT"],
        }

    def search(self, folder_name: Optional[str] = "INBOX", *, after_uid: int = 0) -> list:
        """Search the selected folder for UIDs above the checkpoint."""
        if folder_name is not None:
            self.select_folder(folder_name)
        criteria = ["UID", f"{after_uid + 1}:*"] if after_uid else ["ALL"]
        return sorted(uid for uid in self._client.search(criteria) if uid > after_uid)

    def idle(self):
        """Enter IDLE mode (returns immediately)."""
        if not self.is_connected:
            raise IMAPClientError("No IMAP connection")
        try:
            self._client.idle()
        except LibraryIMAPError as e:
            raise IMAPClientError(f"IDLE error: {e}")
    
    def idle_check(self, timeout=None):
        """Check for IDLE responses."""
        if not self.is_connected:
            raise IMAPClientError("No IMAP connection")
        try:
            return self._client.idle_check(timeout=timeout)
        except LibraryIMAPError as e:
            raise IMAPClientError(f"IDLE check error: {e}")
    
    def idle_done(self) -> Tuple[Any, list]:
        """Exit IDLE mode and return (command_text, responses)."""
        if not self.is_connected:
            raise IMAPClientError("No IMAP connection")
        try:
            return self._client.idle_done()
        except LibraryIMAPError as e:
            raise IMAPClientError(f"IDLE done error: {e}")
    
    def fetch_message(self, uid: int, folder_name: Optional[str] = "INBOX") -> Optional[dict]:
        """Fetch message content by UID, returning parsed body parts."""
        if not self.is_connected:
            raise IMAPClientError("No IMAP connection")
        if folder_name is not None:
            self.select_folder(folder_name)
        data = self._client.fetch(uid, ["BODY.PEEK[]"])
        if uid not in data:
            return None  # The message was removed after SEARCH.
        body_raw = data[uid][b"BODY[]"]
        headers = BytesHeaderParser(policy=policy.default).parsebytes(body_raw)
        return {
            "uid": uid,
            "subject": str(headers.get("Subject", "")),
            "from": str(headers.get("From", "")),
            "date": str(headers.get("Date", "")),
            "body_raw": body_raw,
        }
