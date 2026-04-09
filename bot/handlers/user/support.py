"""
Система тикетов поддержки для пользователей.

Позволяет пользователям создавать тикеты и переписываться с администраторами.
"""
import logging
from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import StateFilter

from database.requests import (
    get_or_create_user,
    is_user_banned,
    get_user_internal_id,
    is_ticket_support_enabled,
    create_ticket,
    get_user_tickets,
    get_ticket,
    get_ticket_messages,
    add_ticket_message,
    close_ticket,
)
from bot.utils.text import safe_edit_or_send, escape_html

logger = logging.getLogger(__name__)

router = Router()


class TicketStates(StatesGroup):
    waiting_for_subject = State()
    waiting_for_reply = State()


def _ticket_status_label(status: str) -> str:
    return "🟢 Открыт" if status == 'open' else "🔴 Закрыт"


def _tickets_list_kb(tickets: list):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    for t in tickets:
        status_icon = "🟢" if t['status'] == 'open' else "🔴"
        builder.row(InlineKeyboardButton(
            text=f"{status_icon} #{t['id']} — {t['subject'][:30]}",
            callback_data=f"ticket_view:{t['id']}"
        ))
    builder.row(InlineKeyboardButton(text="✏️ Новый тикет", callback_data="ticket_new"))
    builder.row(InlineKeyboardButton(text="🈴 На главную", callback_data="start"))
    return builder.as_markup()


def _ticket_view_kb(ticket_id: int, status: str):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    if status == 'open':
        builder.row(InlineKeyboardButton(text="💬 Ответить", callback_data=f"ticket_reply:{ticket_id}"))
        builder.row(InlineKeyboardButton(text="✅ Закрыть тикет", callback_data=f"ticket_close:{ticket_id}"))
    builder.row(InlineKeyboardButton(text="⬅️ Мои тикеты", callback_data="support_tickets"))
    builder.row(InlineKeyboardButton(text="🈴 На главную", callback_data="start"))
    return builder.as_markup()


def _cancel_kb(back_callback: str = "support_tickets"):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=back_callback))
    return builder.as_markup()


@router.callback_query(F.data == "support_tickets")
async def show_tickets_list(callback: CallbackQuery, state: FSMContext):
    """Показывает список тикетов пользователя."""
    user_id = callback.from_user.id
    if is_user_banned(user_id):
        await callback.answer("⛔ Доступ заблокирован", show_alert=True)
        return
    if not is_ticket_support_enabled():
        await callback.answer("❌ Система тикетов временно недоступна", show_alert=True)
        return
    await state.clear()
    internal_id = get_user_internal_id(user_id)
    if not internal_id:
        await callback.answer("❌ Ошибка пользователя", show_alert=True)
        return
    tickets = get_user_tickets(internal_id)
    if tickets:
        text = "🎫 <b>Мои тикеты</b>\n\nВыберите тикет для просмотра или создайте новый:"
    else:
        text = "🎫 <b>Мои тикеты</b>\n\nУ вас пока нет обращений в поддержку.\nНажмите «Новый тикет» чтобы создать обращение."
    await safe_edit_or_send(callback.message, text, reply_markup=_tickets_list_kb(tickets))
    await callback.answer()


@router.callback_query(F.data == "ticket_new")
async def start_new_ticket(callback: CallbackQuery, state: FSMContext):
    """Начало создания нового тикета."""
    user_id = callback.from_user.id
    if is_user_banned(user_id):
        await callback.answer("⛔ Доступ заблокирован", show_alert=True)
        return
    if not is_ticket_support_enabled():
        await callback.answer("❌ Система тикетов временно недоступна", show_alert=True)
        return
    await state.set_state(TicketStates.waiting_for_subject)
    text = (
        "✏️ <b>Новый тикет</b>\n\n"
        "Опишите вашу проблему или вопрос в одном сообщении.\n"
        "Постарайтесь быть конкретными — это поможет нам ответить быстрее."
    )
    await safe_edit_or_send(callback.message, text, reply_markup=_cancel_kb())
    await callback.answer()


@router.message(TicketStates.waiting_for_subject)
async def create_new_ticket(message: Message, state: FSMContext):
    """Создаёт тикет с введённым текстом."""
    user_id = message.from_user.id
    if is_user_banned(user_id):
        return
    text = (message.text or message.caption or "").strip()
    if not text:
        await safe_edit_or_send(message, "❌ Введите текст обращения:")
        return
    if len(text) > 2000:
        await safe_edit_or_send(message, "❌ Текст слишком длинный (максимум 2000 символов). Попробуйте сократить:")
        return
    internal_id = get_user_internal_id(user_id)
    if not internal_id:
        await state.clear()
        return
    ticket_id = create_ticket(internal_id, text)
    await state.clear()

    from config import ADMIN_IDS
    username = message.from_user.username or str(user_id)
    admin_text = (
        f"🎫 <b>Новый тикет #{ticket_id}</b>\n\n"
        f"👤 Пользователь: @{escape_html(username)} (<code>{user_id}</code>)\n\n"
        f"📝 <b>Сообщение:</b>\n{escape_html(text)}\n\n"
        f"Ответить: /ticket_{ticket_id}"
    )
    for admin_id in ADMIN_IDS:
        try:
            await message.bot.send_message(admin_id, admin_text)
        except Exception:
            pass

    confirm_text = (
        f"✅ <b>Тикет #{ticket_id} создан</b>\n\n"
        "Наша команда поддержки ответит вам как можно скорее.\n"
        "Вы получите уведомление когда придёт ответ."
    )
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=f"👁 Тикет #{ticket_id}", callback_data=f"ticket_view:{ticket_id}"))
    builder.row(InlineKeyboardButton(text="🈴 На главную", callback_data="start"))
    await safe_edit_or_send(message, confirm_text, reply_markup=builder.as_markup(), force_new=True)


@router.callback_query(F.data.startswith("ticket_view:"))
async def view_ticket(callback: CallbackQuery, state: FSMContext):
    """Просмотр тикета и его сообщений."""
    user_id = callback.from_user.id
    ticket_id = int(callback.data.split(":")[1])
    internal_id = get_user_internal_id(user_id)
    ticket = get_ticket(ticket_id)
    if not ticket or ticket['user_id'] != internal_id:
        await callback.answer("❌ Тикет не найден", show_alert=True)
        return
    messages = get_ticket_messages(ticket_id)
    status_label = _ticket_status_label(ticket['status'])
    lines = [
        f"🎫 <b>Тикет #{ticket_id}</b>  {status_label}",
        f"📅 Создан: {ticket['created_at'][:16]}",
        "",
        "─" * 20,
    ]
    for msg in messages:
        sender = "👤 Вы" if msg['sender_type'] == 'user' else "🛠 Поддержка"
        lines.append(f"\n{sender} ({msg['created_at'][11:16]}):")
        lines.append(escape_html(msg['text'] or ""))
    text = "\n".join(lines)
    await safe_edit_or_send(callback.message, text, reply_markup=_ticket_view_kb(ticket_id, ticket['status']))
    await callback.answer()


@router.callback_query(F.data.startswith("ticket_reply:"))
async def start_ticket_reply(callback: CallbackQuery, state: FSMContext):
    """Начало ответа на тикет."""
    ticket_id = int(callback.data.split(":")[1])
    user_id = callback.from_user.id
    internal_id = get_user_internal_id(user_id)
    ticket = get_ticket(ticket_id)
    if not ticket or ticket['user_id'] != internal_id or ticket['status'] != 'open':
        await callback.answer("❌ Невозможно ответить на этот тикет", show_alert=True)
        return
    await state.set_state(TicketStates.waiting_for_reply)
    await state.update_data(reply_ticket_id=ticket_id)
    text = f"💬 <b>Ответ в тикет #{ticket_id}</b>\n\nВведите ваше сообщение:"
    await safe_edit_or_send(callback.message, text, reply_markup=_cancel_kb(f"ticket_view:{ticket_id}"))
    await callback.answer()


@router.message(TicketStates.waiting_for_reply)
async def send_ticket_reply(message: Message, state: FSMContext):
    """Отправляет ответ пользователя в тикет."""
    user_id = message.from_user.id
    data = await state.get_data()
    ticket_id = data.get('reply_ticket_id')
    if not ticket_id:
        await state.clear()
        return
    text = (message.text or message.caption or "").strip()
    if not text:
        await safe_edit_or_send(message, "❌ Введите текст ответа:")
        return
    if len(text) > 2000:
        await safe_edit_or_send(message, "❌ Текст слишком длинный (максимум 2000 символов):")
        return
    ticket = get_ticket(ticket_id)
    internal_id = get_user_internal_id(user_id)
    if not ticket or ticket['user_id'] != internal_id:
        await state.clear()
        return
    add_ticket_message(ticket_id, 'user', text, message.message_id)
    await state.clear()

    from config import ADMIN_IDS
    username = message.from_user.username or str(user_id)
    admin_text = (
        f"💬 <b>Ответ в тикет #{ticket_id}</b>\n\n"
        f"👤 Пользователь: @{escape_html(username)} (<code>{user_id}</code>)\n\n"
        f"📝 {escape_html(text)}"
    )
    for admin_id in ADMIN_IDS:
        try:
            await message.bot.send_message(admin_id, admin_text)
        except Exception:
            pass

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=f"👁 Тикет #{ticket_id}", callback_data=f"ticket_view:{ticket_id}"))
    builder.row(InlineKeyboardButton(text="🈴 На главную", callback_data="start"))
    await safe_edit_or_send(message, "✅ Ответ отправлен!", reply_markup=builder.as_markup(), force_new=True)


@router.callback_query(F.data.startswith("ticket_close:"))
async def close_user_ticket(callback: CallbackQuery, state: FSMContext):
    """Пользователь закрывает свой тикет."""
    ticket_id = int(callback.data.split(":")[1])
    user_id = callback.from_user.id
    internal_id = get_user_internal_id(user_id)
    ticket = get_ticket(ticket_id)
    if not ticket or ticket['user_id'] != internal_id:
        await callback.answer("❌ Тикет не найден", show_alert=True)
        return
    close_ticket(ticket_id)
    await callback.answer("✅ Тикет закрыт")
    await view_ticket(callback, state)
