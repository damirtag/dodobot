import asyncio
from html import escape

from aiogram import Router, F
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message
from aiogram.filters import Command
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder


from src.database.actions.user import get_all_users, get_user
from src.database.base import db_manager
from src.utils.paginate import ITEMS_PER_PAGE, paginate_keyboard
from src.utils.logger import logger
from src.misc.decorators.is_admin import admin_only, admin_only_callback

router = Router()

async def telegram_profile(bot, telegram_id):
    try:
        return await bot.get_chat(telegram_id)
    except TelegramAPIError:
        return None


async def user_keyboard(bot, users, page):
    start = page * ITEMS_PER_PAGE
    visible = users[start:start + ITEMS_PER_PAGE]
    profiles = await asyncio.gather(*(telegram_profile(bot, user.telegram_id) for user in visible))
    labels = {
        user.telegram_id: profile.full_name or profile.username or str(user.telegram_id)
        for user, profile in zip(visible, profiles) if profile
    }
    return paginate_keyboard(users, page, "user", user_labels=labels)


@router.message(Command("users"), F.chat.type == "private")
@admin_only()
async def list_users(message: Message):
    async for session in db_manager.get_session():
        try:
            users = await get_all_users(session)

            if not users:
                await message.reply("Нет пользователей.")
                return
            markup = await user_keyboard(message.bot, users, 0)
            await message.reply("Список пользователей:", reply_markup=markup)

        except Exception as e:
            await message.reply("Ошибка при получении списка пользователей.")
            logger.error(f"SQLAlchemyError: {e}")


@router.callback_query(F.message.chat.type == "private", F.data.regexp(r"^user_\d+$"))
@admin_only_callback()
async def show_user_details(callback: CallbackQuery):
    telegram_id = int(callback.data.split("_")[1])

    async for session in db_manager.get_session():
        try:
            user = await get_user(session, telegram_id)

            if not user:
                await callback.message.edit_text("Пользователь не найден.")
                return

            builder = InlineKeyboardBuilder()
            builder.button(
                text='К юзерам',
                callback_data='back_to_users'
            )

            profile = await telegram_profile(callback.bot, telegram_id)
            name = profile.full_name if profile else None
            username = f"@{profile.username}" if profile and profile.username else "—"
            user_details = (
                f"ID: {user.id}\n"
                f"Telegram ID: {user.telegram_id}\n"
                f"Имя: {name or '—'}\n"
                f"Имя пользователя: {username}\n"
                f"Country ID: {user.country_id}\n"
                f"Pizzeria ID: {user.pizzeria_id}\n"
                f"Active: {'Yes' if user.is_active else 'No'}\n"
                f"Active Since: {user.active_since}\n"
                f"Failed Notifications: {user.failed_notifications}\n"
                f"Notification Time: {user.notification_time}\n"
                f"Created At: {user.created_at}\n"
                f"Updated At: {user.updated_at}"
            )

            await callback.message.edit_text(escape(user_details), reply_markup=builder.as_markup(), parse_mode="HTML")

        except Exception as e:
            await callback.message.edit_text("Ошибка при получении данных пользователя.")
            logger.error(f"Error users: {e}")

@router.callback_query(F.message.chat.type == "private", F.data.regexp(r"^page_user_\d+$"))
@admin_only_callback()
async def process_city_page(callback: CallbackQuery):
    page = int(callback.data.split("_")[2])
    async for session in db_manager.get_session():
        users = await get_all_users(session)
        keyboard = await user_keyboard(callback.bot, users, page)
        await callback.message.edit_reply_markup(reply_markup=keyboard)

@router.callback_query(F.message.chat.type == "private", F.data == "back_to_users")
@admin_only_callback()
async def back_to_users(callback: CallbackQuery):
    try:
        async for session in db_manager.get_session():
            users = await get_all_users(session)

            if not users:
                await callback.message.edit_text("Нет пользователей.")
                return

            keyboard = await user_keyboard(callback.bot, users, 0)

            await callback.message.edit_text("Список пользователей:", reply_markup=keyboard)

    except Exception as e:
        await callback.message.edit_text("Ошибка при получении списка пользователей.")
        logger.error(f"Exception: {e}")