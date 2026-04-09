"""
Управление флеш-распродажами в админ-панели.
"""
import logging
from datetime import datetime, timedelta
from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from bot.utils.admin import is_admin
from bot.utils.text import safe_edit_or_send, escape_html

logger = logging.getLogger(__name__)

router = Router()


class FlashSaleStates(StatesGroup):
    waiting_for_discount = State()
    waiting_for_duration = State()
    waiting_for_text = State()


def _flash_sale_menu_kb(active: bool):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    if active:
        builder.row(InlineKeyboardButton(text="🛑 Завершить распродажу", callback_data="admin_flash_sale_disable"))
    else:
        builder.row(InlineKeyboardButton(text="🔥 Запустить распродажу", callback_data="admin_flash_sale_start"))
    builder.row(InlineKeyboardButton(text="✏️ Изменить скидку %", callback_data="admin_flash_sale_set_discount"))
    builder.row(InlineKeyboardButton(text="⏱ Установить длительность", callback_data="admin_flash_sale_set_duration"))
    builder.row(InlineKeyboardButton(text="📝 Изменить текст", callback_data="admin_flash_sale_set_text"))
    builder.row(
        InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_bot_settings"),
        InlineKeyboardButton(text="🈴 На главную", callback_data="start")
    )
    return builder.as_markup()


async def _show_flash_sale_menu(target, state: FSMContext = None):
    from database.requests import get_flash_sale_info, format_flash_sale_countdown, is_flash_sale_active
    info = get_flash_sale_info()
    active = is_flash_sale_active()
    status_icon = "🔥 Активна" if active else "⚪ Не активна"
    ends_str = "—"
    if info['ends_at']:
        ends_str = info['ends_at'].strftime("%d.%m.%Y %H:%M UTC")
        if active:
            ends_str += f"\n⏳ Осталось: {format_flash_sale_countdown(info['ends_at'])}"
    text = (
        "🔥 <b>Флеш-распродажа</b>\n\n"
        f"📊 Статус: {status_icon}\n"
        f"💸 Скидка: <b>{info['discount_pct']}%</b>\n"
        f"⏰ Конец: <b>{ends_str}</b>\n\n"
        "📝 <b>Текст баннера:</b>\n"
        f"{escape_html(info['text'][:200])}"
    )
    msg = target.message if hasattr(target, 'message') else target
    await safe_edit_or_send(msg, text, reply_markup=_flash_sale_menu_kb(active))


@router.callback_query(F.data == "admin_flash_sale")
async def admin_flash_sale_menu(callback: CallbackQuery, state: FSMContext):
    """Главное меню флеш-распродажи."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.clear()
    await _show_flash_sale_menu(callback, state)
    await callback.answer()


@router.callback_query(F.data == "admin_flash_sale_start")
async def admin_flash_sale_activate(callback: CallbackQuery, state: FSMContext):
    """Запуск флеш-распродажи."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    from database.requests import set_flash_sale, get_flash_sale_discount_pct, get_flash_sale_ends_at
    discount = get_flash_sale_discount_pct()
    ends_at = get_flash_sale_ends_at()
    set_flash_sale(discount, ends_at)
    await callback.answer("🔥 Флеш-распродажа запущена!")
    await _show_flash_sale_menu(callback, state)


@router.callback_query(F.data == "admin_flash_sale_disable")
async def admin_flash_sale_deactivate(callback: CallbackQuery, state: FSMContext):
    """Завершение флеш-распродажи."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    from database.requests import disable_flash_sale
    disable_flash_sale()
    await callback.answer("✅ Флеш-распродажа завершена")
    await _show_flash_sale_menu(callback, state)


@router.callback_query(F.data == "admin_flash_sale_set_discount")
async def admin_flash_sale_set_discount(callback: CallbackQuery, state: FSMContext):
    """Запрос нового процента скидки."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.set_state(FlashSaleStates.waiting_for_discount)
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="admin_flash_sale"))
    await safe_edit_or_send(
        callback.message,
        "💸 <b>Процент скидки</b>\n\nВведите число от 1 до 99:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.message(FlashSaleStates.waiting_for_discount)
async def admin_flash_sale_discount_input(message: Message, state: FSMContext):
    """Сохранение нового процента скидки."""
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if not text.isdigit() or not (1 <= int(text) <= 99):
        await safe_edit_or_send(message, "❌ Введите число от 1 до 99:")
        return
    discount = int(text)
    from database.requests import set_flash_sale, is_flash_sale_active, get_flash_sale_ends_at
    if is_flash_sale_active():
        ends_at = get_flash_sale_ends_at()
        set_flash_sale(discount, ends_at)
    else:
        from database.db_flash_sale import _set_setting
        _set_setting('flash_sale_discount_pct', str(discount))
    await state.clear()
    try:
        await message.delete()
    except Exception:
        pass

    class FakeCallback:
        def __init__(self, msg, user_obj):
            self.message = msg
            self.from_user = user_obj
            self.data = "admin_flash_sale"
            self.bot = msg.bot
        async def answer(self, *args, **kwargs):
            pass

    fake = FakeCallback(message, message.from_user)
    await _show_flash_sale_menu(fake, state)


@router.callback_query(F.data == "admin_flash_sale_set_duration")
async def admin_flash_sale_set_duration(callback: CallbackQuery, state: FSMContext):
    """Запрос длительности распродажи."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.set_state(FlashSaleStates.waiting_for_duration)
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="admin_flash_sale"))
    await safe_edit_or_send(
        callback.message,
        "⏱ <b>Длительность распродажи</b>\n\n"
        "Введите длительность в часах (например: 6) или 0 — без ограничения:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.message(FlashSaleStates.waiting_for_duration)
async def admin_flash_sale_duration_input(message: Message, state: FSMContext):
    """Сохранение длительности распродажи."""
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if not text.isdigit() or int(text) < 0:
        await safe_edit_or_send(message, "❌ Введите целое число (часы) или 0:")
        return
    hours = int(text)
    ends_at = datetime.utcnow() + timedelta(hours=hours) if hours > 0 else None
    from database.db_flash_sale import _set_setting
    _set_setting('flash_sale_ends_at', ends_at.isoformat() if ends_at else '')
    await state.clear()
    try:
        await message.delete()
    except Exception:
        pass

    class FakeCallback:
        def __init__(self, msg, user_obj):
            self.message = msg
            self.from_user = user_obj
            self.data = "admin_flash_sale"
            self.bot = msg.bot
        async def answer(self, *args, **kwargs):
            pass

    fake = FakeCallback(message, message.from_user)
    await _show_flash_sale_menu(fake, state)


@router.callback_query(F.data == "admin_flash_sale_set_text")
async def admin_flash_sale_set_text(callback: CallbackQuery, state: FSMContext):
    """Запрос нового текста баннера."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.set_state(FlashSaleStates.waiting_for_text)
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="admin_flash_sale"))
    await safe_edit_or_send(
        callback.message,
        "📝 <b>Текст баннера</b>\n\n"
        "Введите текст (HTML). Доступные теги:\n"
        "• <code>%скидка%</code> — процент скидки\n"
        "• <code>%таймер%</code> — обратный счётчик\n\n"
        "Например:\n"
        "<code>🔥 Скидка %скидка%%! Успей до %таймер%</code>",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.message(FlashSaleStates.waiting_for_text)
async def admin_flash_sale_text_input(message: Message, state: FSMContext):
    """Сохранение текста баннера."""
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if not text:
        await safe_edit_or_send(message, "❌ Введите текст:")
        return
    from database.db_flash_sale import _set_setting
    _set_setting('flash_sale_text', text)
    await state.clear()
    try:
        await message.delete()
    except Exception:
        pass

    class FakeCallback:
        def __init__(self, msg, user_obj):
            self.message = msg
            self.from_user = user_obj
            self.data = "admin_flash_sale"
            self.bot = msg.bot
        async def answer(self, *args, **kwargs):
            pass

    fake = FakeCallback(message, message.from_user)
    await _show_flash_sale_menu(fake, state)
