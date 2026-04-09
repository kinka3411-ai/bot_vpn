"""
Управление тикетами поддержки в админ-панели.
"""
import logging
from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import Command

from bot.utils.admin import is_admin
from bot.utils.text import safe_edit_or_send, escape_html

logger = logging.getLogger(__name__)

router = Router()


class AdminTicketStates(StatesGroup):
    waiting_for_reply = State()


def _ticket_list_kb(tickets: list, show_all: bool = False):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    for t in tickets:
        status_icon = "🟢" if t['status'] == 'open' else "🔴"
        username = f"@{t['username']}" if t.get('username') else f"id{t['telegram_id']}"
        builder.row(InlineKeyboardButton(
            text=f"{status_icon} #{t['id']} {username[:15]}: {t['subject'][:25]}",
            callback_data=f"admin_ticket_view:{t['id']}"
        ))
    toggle_text = "📋 Только открытые" if show_all else "📂 Все тикеты"
    toggle_cb = "admin_tickets_open" if show_all else "admin_tickets_all"
    builder.row(InlineKeyboardButton(text=toggle_text, callback_data=toggle_cb))
    builder.row(
        InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_panel"),
        InlineKeyboardButton(text="🈴 На главную", callback_data="start")
    )
    return builder.as_markup()


def _ticket_view_kb(ticket_id: int, status: str):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="💬 Ответить", callback_data=f"admin_ticket_reply:{ticket_id}"))
    if status == 'open':
        builder.row(InlineKeyboardButton(text="✅ Закрыть тикет", callback_data=f"admin_ticket_close:{ticket_id}"))
    else:
        builder.row(InlineKeyboardButton(text="🔄 Переоткрыть", callback_data=f"admin_ticket_reopen:{ticket_id}"))
    builder.row(InlineKeyboardButton(text="⬅️ К тикетам", callback_data="admin_tickets_open"))
    return builder.as_markup()


@router.callback_query(F.data == "admin_tickets_open")
async def admin_tickets_open(callback: CallbackQuery, state: FSMContext):
    """Список открытых тикетов."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    from database.requests import get_open_tickets, get_ticket_count_by_status
    tickets = get_open_tickets()
    total_open = get_ticket_count_by_status('open')
    text = f"🎫 <b>Тикеты поддержки</b>\n\n📬 Открытых: {total_open}"
    if not tickets:
        text += "\n\nОткрытых тикетов нет."
    await safe_edit_or_send(callback.message, text, reply_markup=_ticket_list_kb(tickets, show_all=False))
    await callback.answer()


@router.callback_query(F.data == "admin_tickets_all")
async def admin_tickets_all(callback: CallbackQuery, state: FSMContext):
    """Все тикеты."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    from database.requests import get_all_tickets
    tickets = get_all_tickets(limit=30)
    text = f"🎫 <b>Все тикеты</b> (последние {len(tickets)})"
    if not tickets:
        text += "\n\nТикетов пока нет."
    await safe_edit_or_send(callback.message, text, reply_markup=_ticket_list_kb(tickets, show_all=True))
    await callback.answer()


@router.callback_query(F.data.startswith("admin_ticket_view:"))
async def admin_view_ticket(callback: CallbackQuery, state: FSMContext):
    """Просмотр тикета."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    ticket_id = int(callback.data.split(":")[1])
    from database.requests import get_ticket, get_ticket_messages
    ticket = get_ticket(ticket_id)
    if not ticket:
        await callback.answer("❌ Тикет не найден", show_alert=True)
        return
    messages = get_ticket_messages(ticket_id)
    status_label = "🟢 Открыт" if ticket['status'] == 'open' else "🔴 Закрыт"
    username = f"@{ticket['username']}" if ticket.get('username') else f"id{ticket['telegram_id']}"
    lines = [
        f"🎫 <b>Тикет #{ticket_id}</b>  {status_label}",
        f"👤 Пользователь: {escape_html(username)} (<code>{ticket['telegram_id']}</code>)",
        f"📅 Создан: {ticket['created_at'][:16]}",
        "",
        "─" * 20,
    ]
    for msg in messages[-20:]:
        sender = "👤 Пользователь" if msg['sender_type'] == 'user' else "🛠 Администратор"
        lines.append(f"\n{sender} ({msg['created_at'][11:16]}):")
        lines.append(escape_html(msg['text'] or ""))
    text = "\n".join(lines)
    await safe_edit_or_send(callback.message, text, reply_markup=_ticket_view_kb(ticket_id, ticket['status']))
    await callback.answer()


@router.callback_query(F.data.startswith("admin_ticket_reply:"))
async def admin_start_reply(callback: CallbackQuery, state: FSMContext):
    """Начало ответа на тикет."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    ticket_id = int(callback.data.split(":")[1])
    await state.set_state(AdminTicketStates.waiting_for_reply)
    await state.update_data(reply_ticket_id=ticket_id)
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"admin_ticket_view:{ticket_id}"))
    text = f"💬 <b>Ответ в тикет #{ticket_id}</b>\n\nВведите текст ответа:"
    await safe_edit_or_send(callback.message, text, reply_markup=builder.as_markup())
    await callback.answer()


@router.message(AdminTicketStates.waiting_for_reply)
async def admin_send_reply(message: Message, state: FSMContext):
    """Отправляет ответ администратора пользователю."""
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    ticket_id = data.get('reply_ticket_id')
    if not ticket_id:
        await state.clear()
        return
    reply_text = (message.text or "").strip()
    if not reply_text:
        await safe_edit_or_send(message, "❌ Введите текст ответа:")
        return
    from database.requests import get_ticket, add_ticket_message
    ticket = get_ticket(ticket_id)
    if not ticket:
        await state.clear()
        return
    add_ticket_message(ticket_id, 'admin', reply_text, message.message_id)
    await state.clear()

    user_tg_id = ticket['telegram_id']
    user_text = (
        f"📨 <b>Ответ по тикету #{ticket_id}</b>\n\n"
        f"🛠 <b>Поддержка:</b>\n{escape_html(reply_text)}"
    )
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton
    user_builder = InlineKeyboardBuilder()
    user_builder.row(InlineKeyboardButton(text=f"👁 Тикет #{ticket_id}", callback_data=f"ticket_view:{ticket_id}"))
    try:
        await message.bot.send_message(user_tg_id, user_text, reply_markup=user_builder.as_markup())
    except Exception as e:
        logger.warning(f"Не удалось доставить ответ пользователю {user_tg_id}: {e}")

    try:
        await message.delete()
    except Exception:
        pass

    class FakeCallback:
        def __init__(self, msg, user_obj):
            self.message = msg
            self.from_user = user_obj
            self.data = f"admin_ticket_view:{ticket_id}"
            self.bot = msg.bot
        async def answer(self, *args, **kwargs):
            pass

    fake = FakeCallback(message, message.from_user)
    await admin_view_ticket(fake, state)


@router.callback_query(F.data.startswith("admin_ticket_close:"))
async def admin_close_ticket(callback: CallbackQuery, state: FSMContext):
    """Закрывает тикет."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    ticket_id = int(callback.data.split(":")[1])
    from database.requests import close_ticket, get_ticket
    close_ticket(ticket_id)
    ticket = get_ticket(ticket_id)
    if ticket:
        try:
            await callback.bot.send_message(
                ticket['telegram_id'],
                f"✅ <b>Тикет #{ticket_id} закрыт</b>\n\nЕсли у вас остались вопросы, создайте новый тикет."
            )
        except Exception:
            pass
    await callback.answer("✅ Тикет закрыт")
    await admin_view_ticket(callback, state)


@router.callback_query(F.data.startswith("admin_ticket_reopen:"))
async def admin_reopen_ticket(callback: CallbackQuery, state: FSMContext):
    """Переоткрывает тикет."""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    ticket_id = int(callback.data.split(":")[1])
    from database.requests import reopen_ticket
    reopen_ticket(ticket_id)
    await callback.answer("🔄 Тикет переоткрыт")
    await admin_view_ticket(callback, state)


@router.message(Command(commands=["ticket_"]))
async def admin_ticket_by_command(message: Message, state: FSMContext):
    """Быстрый просмотр тикета по команде /ticket_N."""
    pass
