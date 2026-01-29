from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ..core.config import settings

logger = logging.getLogger(__name__)

DB_PATH = settings.sqlite_db_file

class ChatHistoryManager:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _ensure_db_dir(self) -> None:
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            # Best effort; sqlite will error with a clear message if unwritable.
            pass

    def _connect(self, *, row_factory: bool = False) -> sqlite3.Connection:
        self._ensure_db_dir()
        conn = sqlite3.connect(
            self.db_path,
            timeout=float(settings.sqlite_timeout_secs),
            check_same_thread=False,
        )
        if row_factory:
            conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute(f"PRAGMA busy_timeout={int(settings.sqlite_busy_timeout_ms)};")
        except Exception:
            # Best-effort pragmas; continue even if not supported.
            pass
        return conn

    def _init_db(self):
        """Initialize the SQLite database with history and profile tables."""
        try:
            conn = self._connect()
            cursor = conn.cursor()
            
            # Short-term Memory: Chat History
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS chat_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_conversation_id 
                ON chat_history(conversation_id)
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_conversation_id_id
                ON chat_history(conversation_id, id)
            """)

            # Threads Metadata
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS threads (
                    conversation_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    title TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_threads 
                ON threads(user_id)
            """)

            # User Accounts (New for Auth)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    hashed_password TEXT NOT NULL,
                    full_name TEXT,
                    is_active BOOLEAN DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Long-term Memory: User Profiles (Semantic Memory)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_profiles (
                    user_id TEXT PRIMARY KEY,
                    profile_data TEXT NOT NULL, -- JSON string
                    last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            conn.commit()
            conn.close()
        except Exception as e:
            logger.exception("Error initializing DB")

    def get_thread(self, conversation_id: str) -> Optional[Dict[str, Any]]:
        """Get thread details."""
        try:
            with self._connect(row_factory=True) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM threads WHERE conversation_id = ?", (conversation_id,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.exception("Error fetching thread")
            return None

    def create_user(self, user_dict: Dict[str, Any]):
        """Create a new user."""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO users (id, email, hashed_password, full_name) VALUES (?, ?, ?, ?)",
                    (user_dict['id'], user_dict['email'], user_dict['hashed_password'], user_dict['full_name'])
                )
                conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False # Email exists
        except Exception as e:
            logger.exception("Error creating user")
            return False

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        """Get user by email."""
        try:
            with self._connect(row_factory=True) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM users WHERE email = ?", (email,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.exception("Error fetching user")
            return None

    def create_thread(self, conversation_id: str, user_id: str, title: str = "New Chat"):
        """Create a new chat thread."""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO threads (conversation_id, user_id, title, created_at, last_updated)
                    VALUES (?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                    ON CONFLICT(conversation_id) DO UPDATE SET
                        last_updated=CURRENT_TIMESTAMP
                    """,
                    (conversation_id, user_id, title),
                )
                conn.commit()
        except Exception as e:
            logger.exception("Error creating thread")

    def get_user_threads(self, user_id: str) -> List[Dict[str, Any]]:
        """List all threads for a user (exact match)."""
        return self.get_user_threads_any([user_id])

    def get_user_threads_any(self, user_ids: Sequence[str]) -> List[Dict[str, Any]]:
        """List threads for any of the provided user identifiers.

        This supports backward compatibility when older rows used email instead of UUID.
        """
        cleaned = [u for u in user_ids if u]
        if not cleaned:
            return []

        try:
            placeholders = ",".join(["?"] * len(cleaned))
            with self._connect(row_factory=True) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    f"SELECT * FROM threads WHERE user_id IN ({placeholders}) ORDER BY last_updated DESC",
                    tuple(cleaned),
                )
                rows = cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception:
            logger.exception("Error listing threads")
            return []

    def update_thread_last_active(self, conversation_id: str):
        """Update the last_updated timestamp of a thread."""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE threads SET last_updated = CURRENT_TIMESTAMP WHERE conversation_id = ?",
                    (conversation_id,)
                )
                conn.commit()
        except Exception as e:
            logger.exception("Error updating thread")

    def update_thread_title(self, conversation_id: str, title: str):
        """Update thread title."""
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE threads SET title = ? WHERE conversation_id = ?",
                    (title, conversation_id)
                )
                conn.commit()
        except Exception as e:
            logger.exception("Error updating thread title")

    def prune_history(self, conversation_id: str, keep_last: int) -> None:
        if not conversation_id or keep_last <= 0:
            return
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    DELETE FROM chat_history
                    WHERE conversation_id = ?
                      AND id NOT IN (
                        SELECT id FROM chat_history
                        WHERE conversation_id = ?
                        ORDER BY id DESC
                        LIMIT ?
                      )
                    """,
                    (conversation_id, conversation_id, int(keep_last)),
                )
                conn.commit()
        except Exception:
            logger.exception("Error pruning history")

    def add_message(self, conversation_id: str, role: str, content: str):
        """Add a message to the short-term history."""
        if not conversation_id:
            return

        content = content or ""
        max_len = int(settings.message_max_chars)
        if max_len > 0 and len(content) > max_len:
            content = content[:max_len]
        
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO chat_history (conversation_id, role, content) VALUES (?, ?, ?)",
                    (conversation_id, role, content)
                )
                conn.commit()
            self.prune_history(conversation_id, int(settings.history_max_messages_per_thread))
        except Exception as e:
            logger.exception("Error adding message")

    def get_history(self, conversation_id: str, limit: int = 20) -> List[Dict[str, str]]:
        """Retrieve recent chat history for a session (Short-term memory)."""
        if not conversation_id:
            return []

        try:
            with self._connect(row_factory=True) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT role, content, timestamp
                    FROM (
                        SELECT id, role, content, timestamp
                        FROM chat_history
                        WHERE conversation_id = ?
                        ORDER BY id DESC
                        LIMIT ?
                    )
                    ORDER BY id ASC
                    """,
                    (conversation_id, int(limit)),
                )
                rows = cursor.fetchall()
                return [
                    {"role": row["role"], "content": row["content"], "timestamp": row["timestamp"]}
                    for row in rows
                ]
            
        except Exception as e:
            logger.exception("Error retrieving history")
            return []

    def upsert_profile(self, user_id: str, profile_data: Dict[str, Any]):
        """Update the long-term semantic memory (User Profile)."""
        if not user_id:
            return

        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                json_data = json.dumps(profile_data)
                cursor.execute("""
                    INSERT INTO user_profiles (user_id, profile_data, last_updated) 
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(user_id) DO UPDATE SET 
                        profile_data=excluded.profile_data,
                        last_updated=CURRENT_TIMESTAMP
                """, (user_id, json_data))
                conn.commit()
        except Exception as e:
            logger.exception("Error upserting profile")

    def get_profile(self, user_id: str) -> Dict[str, Any]:
        """Retrieve the long-term semantic memory (User Profile)."""
        if not user_id:
            return {}

        try:
            with self._connect(row_factory=True) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT profile_data FROM user_profiles WHERE user_id = ?", (user_id,))
                row = cursor.fetchone()
            
            if row:
                return json.loads(row["profile_data"])
            return {}
        except Exception as e:
            logger.exception("Error retrieving profile")
            return {}

# Singleton instance
history_manager = ChatHistoryManager()
