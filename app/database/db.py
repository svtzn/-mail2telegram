"""
SQLite repository for storing email processing state.
Stores UIDVALIDITY, last processed UID, and message status.
"""
import sqlite3
from pathlib import Path
from typing import Optional


class Database:
    """Database management."""
    
    def __init__(self, db_path: str):
        """Initialize database with given path.
        
        Args:
            db_path: Database file path
        """
        self.db_path = Path(db_path)
        # Создаём директорию, если её нет
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
    
    def _get_connection(self):
        """Get database connection."""
        return sqlite3.connect(str(self.db_path), check_same_thread=False)
    
    def initialize(self):
        """Создать таблицы базы данных при первом запуске."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Table for storing folder state (UIDVALIDITY, last processed UID)
        cursor.execute("""
            /* Таблица folder_state */
            CREATE TABLE IF NOT EXISTS folder_state (
                folder_name TEXT PRIMARY KEY,
                uidvalidity INTEGER,
                last_uid INTEGER,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        columns = {row[1] for row in cursor.execute("PRAGMA table_info(folder_state)")}
        if "checkpoint_version" not in columns:
            # Older releases stored UIDNEXT, the first UID still to process.
            cursor.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in cursor.execute("PRAGMA table_info(folder_state)")}
            if "checkpoint_version" not in columns:
                cursor.execute(
                    "ALTER TABLE folder_state ADD COLUMN checkpoint_version INTEGER NOT NULL DEFAULT 1"
                )
                cursor.execute("UPDATE folder_state SET last_uid = MAX(0, last_uid - 1)")

        conn.commit()
        conn.close()
    
    def get_folder_state(self, folder_name: str) -> Optional[dict]:
        """Get folder state (UIDVALIDITY and last UID)."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT uidvalidity, last_uid 
            FROM folder_state 
            WHERE folder_name = ?
        """, (folder_name,))
        
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return {"uidvalidity": row[0], "last_uid": row[1]}
        return None
    
    def set_folder_state(self, folder_name: str, uidvalidity: int, last_uid: int):
        """Save folder state."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT OR REPLACE INTO folder_state (folder_name, uidvalidity, last_uid)
            VALUES (?, ?, ?)
        """, (folder_name, uidvalidity, last_uid))
        
        conn.commit()
        conn.close()
