import logging
from datetime import datetime
from typing import Optional, Tuple
from .connection import get_db

logger = logging.getLogger(__name__)

__all__ = [
    'is_flash_sale_active',
    'get_flash_sale_info',
    'set_flash_sale',
    'disable_flash_sale',
    'get_flash_sale_discount_pct',
    'get_flash_sale_ends_at',
    'get_flash_sale_text',
    'format_flash_sale_countdown',
]


def _get_setting(key: str, default: str = '') -> str:
    with get_db() as conn:
        cursor = conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cursor.fetchone()
        return row['value'] if row else default


def _set_setting(key: str, value: str) -> None:
    with get_db() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value)
        )


def is_flash_sale_active() -> bool:
    """Проверяет, активна ли флеш-распродажа прямо сейчас."""
    if _get_setting('flash_sale_enabled', '0') != '1':
        return False
    ends_at_str = _get_setting('flash_sale_ends_at', '')
    if not ends_at_str:
        return True
    try:
        ends_at = datetime.fromisoformat(ends_at_str)
        return datetime.utcnow() < ends_at
    except (ValueError, TypeError):
        return True


def get_flash_sale_ends_at() -> Optional[datetime]:
    """Возвращает время окончания распродажи или None."""
    ends_at_str = _get_setting('flash_sale_ends_at', '')
    if not ends_at_str:
        return None
    try:
        return datetime.fromisoformat(ends_at_str)
    except (ValueError, TypeError):
        return None


def get_flash_sale_discount_pct() -> int:
    """Возвращает процент скидки флеш-распродажи."""
    val = _get_setting('flash_sale_discount_pct', '20')
    try:
        return int(val)
    except (ValueError, TypeError):
        return 20


def get_flash_sale_text() -> str:
    """Возвращает текст флеш-распродажи."""
    return _get_setting('flash_sale_text', '🔥 <b>Флеш-распродажа!</b>\n\nСкидка %скидка%% на все тарифы!\nОсталось времени: %таймер%')


def get_flash_sale_info() -> dict:
    """Возвращает все данные флеш-распродажи."""
    return {
        'enabled': _get_setting('flash_sale_enabled', '0') == '1',
        'active': is_flash_sale_active(),
        'discount_pct': get_flash_sale_discount_pct(),
        'ends_at': get_flash_sale_ends_at(),
        'text': get_flash_sale_text(),
    }


def set_flash_sale(discount_pct: int, ends_at: Optional[datetime] = None, text: str = None) -> None:
    """
    Включает флеш-распродажу.

    Args:
        discount_pct: Процент скидки (1-99)
        ends_at: Время окончания (UTC), None = без ограничения
        text: Кастомный текст (None = оставить текущий)
    """
    _set_setting('flash_sale_enabled', '1')
    _set_setting('flash_sale_discount_pct', str(max(1, min(99, discount_pct))))
    if ends_at is not None:
        _set_setting('flash_sale_ends_at', ends_at.isoformat())
    else:
        _set_setting('flash_sale_ends_at', '')
    if text is not None:
        _set_setting('flash_sale_text', text)
    logger.info(f"Флеш-распродажа включена: {discount_pct}%, до {ends_at}")


def disable_flash_sale() -> None:
    """Выключает флеш-распродажу."""
    _set_setting('flash_sale_enabled', '0')
    logger.info("Флеш-распродажа выключена")


def format_flash_sale_countdown(ends_at: Optional[datetime]) -> str:
    """
    Форматирует обратный счётчик до конца распродажи.

    Args:
        ends_at: Время окончания в UTC

    Returns:
        Строка вида «2ч 35м» или «∞» если нет ограничения
    """
    if ends_at is None:
        return "∞"
    delta = ends_at - datetime.utcnow()
    if delta.total_seconds() <= 0:
        return "завершена"
    total_seconds = int(delta.total_seconds())
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    if hours > 0:
        return f"{hours}ч {minutes}м {seconds}с"
    elif minutes > 0:
        return f"{minutes}м {seconds}с"
    else:
        return f"{seconds}с"
