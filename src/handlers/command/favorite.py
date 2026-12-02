import asyncio

import aiohttp

from aiogram import F, Router, types
from aiogram.filters import Command
from datetime import datetime, timedelta
from pytz import timezone
from src.services.dodo_api import DodoAPI

from src.database.actions.user import get_user
from src.database.base import db_manager

router = Router()
dodo_api = DodoAPI()
four_weeks_button = types.InlineKeyboardButton(text="За 4 недели", callback_data="favorite_four_weeks")
trend_button = types.InlineKeyboardButton(text="Последние 7 дней", callback_data="favorite_week")

@router.message(Command("favorite"))
async def user_favorite_handler(m: types.Message):
    user_id = m.from_user.id
    async for session in db_manager.get_session():
        user = await get_user(session, user_id)
        if not user or not user.is_active or not user.pizzeria_id:
            await m.answer("У тебя нет любимой пиццерии, для начала выбери пиццерию")
            return

        pizzeria_data = await dodo_api.get_pizzeria_details_global(user.country_id, user.pizzeria_id)
        if not pizzeria_data:
            await m.answer("Информация о пиццерии не найдена.")
            return
        
        if isinstance(pizzeria_data, list) and len(pizzeria_data) > 0:
            pizzeria_info = pizzeria_data[0]
        else:
            pizzeria_info = pizzeria_data 
        if isinstance(user.active_since, datetime):
            active_since_date = user.active_since
        else:
            active_since_date = datetime.combine(user.active_since, datetime.min.time())

        formatted_date = active_since_date.strftime("%Yг. %d %b")
        tz = timezone('Asia/Oral')
        active_since_date = tz.localize(active_since_date)
        days_following = (datetime.now(timezone('Asia/Oral')) - active_since_date).days

        message = (
            f'Отслеживаемая пиццерия {pizzeria_info["countryName"]}, {pizzeria_info["pizzeria"]["alias"]}, '
            f'по адресу {pizzeria_info["pizzeria"]["address"]["text"]}'
            f"\n\nЗа этой точкой ты следишь с {formatted_date} ({days_following} дней) "
            f"\n\nЧтобы перестать отслеживать - /stop"
        )
        button = types.InlineKeyboardButton(
            text="📊 Показать доход", callback_data=f"stats_{user.country_id}_{user.pizzeria_id}"
        )
        await m.answer(message, reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[[button], [trend_button, four_weeks_button]]))


@router.callback_query(F.data == "favorite_week")
async def favorite_week(callback: types.CallbackQuery):
    await callback.answer()
    async for session in db_manager.get_session():
        user = await get_user(session, callback.from_user.id)
        if not user or not user.is_active or not user.pizzeria_id:
            await callback.message.answer("Сначала выбери любимую пиццерию.")
            return
        country_id, pizzeria_id = int(user.country_id), int(user.pizzeria_id)
        break

    today = datetime.now(timezone("Asia/Oral")).date()
    dates = [today - timedelta(days=offset) for offset in range(7, 0, -1)]
    results = await asyncio.gather(*(
        dodo_api.get_daily_revenue(country_id, pizzeria_id, day.year, day.month, day.day)
        for day in dates
    ))
    try:
        countries = await dodo_api.get_countries()
    except (OSError, ValueError, asyncio.TimeoutError, aiohttp.ClientError, KeyError):
        countries = []
    currency = next((country.currency for country in countries if country.id == country_id), "")
    lines = ["Последние 7 дней · Выручка и заказы"]
    for day, result in zip(dates, results):
        metric = next((
            metric for country in result or [] if country.countryId == country_id
            for metric in country.metrics if metric.unitId == pizzeria_id
        ), None)
        values = "—" if metric is None else f"{metric.revenue:,.2f} {currency} · {metric.count} зак."
        lines.append(f"{day:%d.%m}  {values}")
    await callback.message.answer("\n".join(lines))


def format_four_weeks(data, country_id, pizzeria_id, monday, currency):
    starts = [monday - timedelta(weeks=offset) for offset in range(5, 0, -1)]
    weeks = {}
    for country in data["countries"]:
        if country["countryId"] != country_id or country["unitId"] != pizzeria_id:
            continue
        for week in country["weeks"]:
            start = datetime.fromisoformat(week["startDay"]).date()
            end = datetime.fromisoformat(week["endDay"]).date()
            if start in starts and end == start + timedelta(days=6):
                weeks[start] = (float(week["revenue"]), int(week["count"]))

    if not any(start in weeks for start in starts[1:]):
        return "Нет данных за последние 4 завершённые недели."

    lines = ["За 4 завершённые недели · Выручка и заказы"]
    for previous, start in zip(starts, starts[1:]):
        end = start + timedelta(days=6)
        values = "—"
        if start in weeks:
            revenue, count = weeks[start]
            values = f"{revenue:,.2f} {currency} · {count:,} зак."
            if previous in weeks:
                prev_revenue, prev_count = weeks[previous]
                changes = [
                    f"{(current - baseline) / baseline:+.1%}" if baseline else "—"
                    for current, baseline in ((revenue, prev_revenue), (count, prev_count))
                ]
                values += f" (к пред. неделе: {changes[0]} / {changes[1]})"
        lines.append(f"{start:%d.%m.%Y}–{end:%d.%m.%Y}  {values}")
    return "\n".join(lines)


@router.callback_query(F.data == "favorite_four_weeks")
async def favorite_four_weeks(callback: types.CallbackQuery):
    await callback.answer()
    async for session in db_manager.get_session():
        user = await get_user(session, callback.from_user.id)
        if not user or not user.is_active or not user.pizzeria_id:
            await callback.message.answer("Сначала выбери любимую пиццерию.")
            return
        country_id, pizzeria_id = user.country_id, user.pizzeria_id
        break

    today = datetime.now(timezone("Asia/Oral")).date()
    monday = today - timedelta(days=today.weekday())
    first_year = (monday - timedelta(weeks=5)).isocalendar()[0]
    last_year = (monday - timedelta(weeks=1)).isocalendar()[0]
    try:
        data, countries = await asyncio.gather(
            dodo_api.get_weekly_history(country_id, pizzeria_id, first_year, last_year),
            dodo_api.get_countries(),
        )
        currency = next((country.currency for country in countries if country.id == country_id), "")
        report = format_four_weeks(data, country_id, pizzeria_id, monday, currency)
    except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError, TypeError, OverflowError):
        report = "Не удалось загрузить данные за 4 недели. Попробуйте позже."
    await callback.message.answer(report)
