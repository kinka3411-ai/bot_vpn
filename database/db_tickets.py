import sqlite3
import logging
from typing import Optional, List, Dict, Any
from .connection import get_db

logger = logging.getLogger(__name__)

__all__ = [
    'create_ticket',
    'get_ticket',
    'get_user_tickets',
    'get_open_tickets',
    'get_all_tickets',
    'close_ticket',
    'reopen_ticket',
    'add_ticket_message',
    'get_ticket_messages',
    'get_ticket_count_by_status',
    'is_ticket_support_enabled',
]


def is_ticket_support_enabled() -> bool:
    """Проверяет, включена ли система тикетов."""
    from .db_settings import get_setting
    return get_setting('ticket_support_enabled', '0') == '1'


def create_ticket(user_id: int, subject: str) -> int:
    """
    Создаёт новый тикет поддержки.

    Args:
        user_id: Внутренний ID пользователя
        subject: Тема/текст первого сообщения

    Returns:
        ID созданного тикета
    """
    with get_db() as conn:
        cursor = conn.execute(
            "INSERT INTO support_tickets (user_id, subject, status) VALUES (?, ?, 'open')",
            (user_id, subject)
        )
        ticket_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO support_messages (ticket_id, sender_type, text) VALUES (?, 'user', ?)",
            (ticket_id, subject)
        )
        logger.info(f"Создан тикет #{ticket_id} от пользователя {user_id}")
        return ticket_id


def get_ticket(ticket_id: int) -> Optional[Dict[str, Any]]:
    """Возвращает тикет по ID."""
    with get_db() as conn:
        cursor = conn.execute(
            """
            SELECT t.*, u.telegram_id, u.username
            FROM support_tickets t
            JOIN users u ON t.user_id = u.id
            WHERE t.id = ?
            """,
            (ticket_id,)
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def get_user_tickets(user_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    """Возвращает тикеты пользователя (последние N)."""
    with get_db() as conn:
        cursor = conn.execute(
            "SELECT * FROM support_tickets WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?",
            (user_id, limit)
        )
        return [dict(row) for row in cursor.fetchall()]


def get_open_tickets() -> List[Dict[str, Any]]:
    """Возвращает все открытые тикеты."""
    with get_db() as conn:
        cursor = conn.execute(
            """
            SELECT t.*, u.telegram_id, u.username
            FROM support_tickets t
            JOIN users u ON t.user_id = u.id
            WHERE t.status = 'open'
            ORDER BY t.created_at ASC
            """
        )
        return [dict(row) for row in cursor.fetchall()]


def get_all_tickets(limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    """Возвращает все тикеты с пагинацией."""
    with get_db() as conn:
        cursor = conn.execute(
            """
            SELECT t.*, u.telegram_id, u.username
            FROM support_tickets t
            JOIN users u ON t.user_id = u.id
            ORDER BY t.updated_at DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset)
        )
        return [dict(row) for row in cursor.fetchall()]


def close_ticket(ticket_id: int) -> bool:
    """Закрывает тикет."""
    with get_db() as conn:
        cursor = conn.execute(
            "UPDATE support_tickets SET status = 'closed', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (ticket_id,)
        )
        return cursor.rowcount > 0


def reopen_ticket(ticket_id: int) -> bool:
    """Переоткрывает тикет."""
    with get_db() as conn:
        cursor = conn.execute(
            "UPDATE support_tickets SET status = 'open', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (ticket_id,)
        )
        return cursor.rowcount > 0


def add_ticket_message(ticket_id: int, sender_type: str, text: str, telegram_message_id: int = None) -> int:
    """
    Добавляет сообщение в тикет.

    Args:
        ticket_id: ID тикета
        sender_type: 'user' или 'admin'
        text: Текст сообщения
        telegram_message_id: ID сообщения в Telegram (опционально)

    Returns:
        ID созданного сообщения
    """
    with get_db() as conn:
        cursor = conn.execute(
            "INSERT INTO support_messages (ticket_id, sender_type, text, telegram_message_id) VALUES (?, ?, ?, ?)",
            (ticket_id, sender_type, text, telegram_message_id)
        )
        conn.execute(
            "UPDATE support_tickets SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (ticket_id,)
        )
        return cursor.lastrowid


def get_ticket_messages(ticket_id: int) -> List[Dict[str, Any]]:
    """Возвращает все сообщения тикета."""
    with get_db() as conn:
        cursor = conn.execute(
            "SELECT * FROM support_messages WHERE ticket_id = ? ORDER BY created_at ASC",
            (ticket_id,)
        )
        return [dict(row) for row in cursor.fetchall()]


def get_ticket_count_by_status(status: str = 'open') -> int:
    """Возвращает количество тикетов по статусу."""
    with get_db() as conn:
        cursor = conn.execute(
            "SELECT COUNT(*) as cnt FROM support_tickets WHERE status = ?",
            (status,)
        )
        row = cursor.fetchone()
        return row['cnt'] if row else 0
