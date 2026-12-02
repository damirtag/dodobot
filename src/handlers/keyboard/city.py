import asyncio
from datetime import datetime, timedelta
from html import escape

import aiohttp
from pytz import timezone
from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from src.services.dodo_api import DodoAPI
from src.utils import paginate, formatting

router = Router()
dodo_api = DodoAPI()

# shortcut: exact menu names filter the overall top five, upgrade when Dodo exposes pizza-only rankings.
PIZZA_NAMES = frozenset({
    "сырная", "пепперони", "пепперони фреш", "чесночный цыпленок",
    "мясная", "сырный цыпленок", "цыпленок ранч", "маргарита", "гавайская",
    "двойная пепперони", "четыре сезона", "овощи и грибы", "додо микс",
})


async def country_pizza_summary(country_code):
    today = datetime.now(timezone("Asia/Oral")).date()
    end = today.replace(day=1) - timedelta(days=1)
    start = end.replace(day=1)
    try:
        rows = await dodo_api.get_top_products_month(country_code, start.isoformat(), end.isoformat())
        pizzas = sorted(
            (row for row in rows if " ".join(row["Name"].casefold().replace("ё", "е").split()) in PIZZA_NAMES),
            key=lambda row: row["OrdersCount"],
            reverse=True,
        )[:5]
        if pizzas:
            lines = [f"<b>Пиццы из топа продуктов</b> ({start:%d.%m.%Y}–{end:%d.%m.%Y})"]
            lines.extend(f"• {escape(row['Name'])} — {row['OrdersCount']:,} зак." for row in pizzas)
            return "\n".join(lines) + "\n\n"
    except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError, TypeError, AttributeError):
        pass
    return ""


def country_keyboard(cities, page, country_id):
    keyboard = paginate.paginate_keyboard(cities, page, f"city_{country_id}")
    keyboard.inline_keyboard.insert(0, [
        InlineKeyboardButton(text="Топ продуктов", callback_data=f"product_periods_{country_id}"),
        InlineKeyboardButton(text="Откуда заказы", callback_data=f"order_sources_{country_id}"),
    ])
    return keyboard


@router.callback_query(F.data.startswith("country_"))
async def show_cities(callback: CallbackQuery):
    country_id = int(callback.data.split("_")[1])
    country = next(c for c in await dodo_api.get_countries() if c.id == int(country_id))

    cities, country_stats, pizza_summary = await asyncio.gather(
        dodo_api.get_cities(country.code),
        dodo_api.get_country_stats(country.code),
        country_pizza_summary(country.code),
    )
    country_stats_message = formatting.format_country_stats(country.name, country_stats)
    
    keyboard = country_keyboard(cities, 0, country_id)
    
    await callback.message.edit_text(
        f"{country_stats_message}\n{pizza_summary}Выберите город:",
        reply_markup=keyboard,
        parse_mode='html'
    )

@router.callback_query(F.data.startswith("page_city_"))
async def process_city_page(callback: CallbackQuery):
    _, _, country_id, page = callback.data.split("_")
    country = next(c for c in await dodo_api.get_countries() if c.id == int(country_id))
    cities = await dodo_api.get_cities(country.code)
    keyboard = country_keyboard(cities, int(page), country_id)
    await callback.message.edit_reply_markup(reply_markup=keyboard)

@router.callback_query(F.data.startswith("city_"))
async def show_city_pizzerias(callback: CallbackQuery):
    country_id, city_id = callback.data.split("_")[1:]
    await render_city_page(callback, country_id, city_id, 0)


@router.callback_query(F.data.startswith("page_pizzeria_"))
async def process_pizzeria_page(callback: CallbackQuery):
    parts = callback.data.split("_")
    if len(parts) != 5:
        await callback.answer("Выберите город заново через /start", show_alert=True)
        return
    _, _, country_id, city_id, page = parts
    await render_city_page(callback, country_id, city_id, int(page))


async def render_city_page(callback, country_id, city_id, page):
    country = next(c for c in await dodo_api.get_countries() if c.id == int(country_id))
    cities = await dodo_api.get_cities(country.code)
    selected_city = next(city for city in cities if str(city.id) == city_id)
    
    city_pizzerias = await dodo_api.get_pizzerias_by_name(country.code, selected_city.name)
    
    keyboard = paginate.paginate_keyboard(
        city_pizzerias, 
        page,
        f"pizzeria_{country_id}",
        country_id=int(country_id),
        city_id=int(city_id)
    )
    
    await callback.message.edit_text(
        f"Пиццерии в городе {selected_city.name}:",
        reply_markup=keyboard,
        parse_mode='html'
    )

@router.callback_query(F.data.regexp(r"^product_periods_\d+$"))
async def product_periods(callback: CallbackQuery):
    await callback.answer()
    country_id = callback.data.rsplit("_", 1)[1]
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Последние 7 дней", callback_data=f"products_week_{country_id}"),
        InlineKeyboardButton(text="Прошлый месяц", callback_data=f"products_month_{country_id}"),
    ]])
    await callback.message.answer("Выберите период для топа продуктов.", reply_markup=keyboard)


def format_order_sources(rows, country, day):
    values = next((row["value"] for row in rows if row["countryId"] == country.id), None)
    heading = f"Откуда заказы · {country.name} · {day:%d.%m.%Y}"
    if not values or not isinstance(values.get("totalCount"), int):
        return f"{heading}\nНет данных за этот день."

    total = values["totalCount"]
    sources = {
        "Mobile": "Приложение", "Site": "Сайт", "Kiosk": "Киоск",
        "Phone": "Телефон", "Restaurant": "Ресторан", "Pizzeria": "Пиццерия",
        "Aggregator": "Агрегаторы", "DefectOrder": "Брак-заказы",
    }
    lines = [heading, f"Всего: {total:,}"]
    for key, label in sources.items():
        count = values.get(f"ordersCountBy{key}")
        if isinstance(count, int):
            share = f" ({count / total:.1%})" if total else ""
            lines.append(f"{label}: {count:,}{share}")
    return "\n".join(lines)


@router.callback_query(F.data.regexp(r"^(products_(week|month)|order_sources)_\d+$"))
async def country_analytics(callback: CallbackQuery):
    await callback.answer()
    action, country_id = callback.data.rsplit("_", 1)
    yesterday = datetime.now(timezone("Asia/Oral")).date() - timedelta(days=1)
    try:
        country = next((c for c in await dodo_api.get_countries() if c.id == int(country_id)), None)
        if country is None:
            report = "Страна не найдена."
        elif action == "order_sources":
            rows = await dodo_api.get_order_sources(yesterday)
            report = format_order_sources(rows, country, yesterday)
        else:
            end = yesterday
            if action == "products_month":
                end = (yesterday + timedelta(days=1)).replace(day=1) - timedelta(days=1)
                start = end.replace(day=1)
            else:
                start = end - timedelta(days=6)
            rows = await dodo_api.get_top_products_month(country.code, start.isoformat(), end.isoformat())
            products = sorted(rows, key=lambda row: row["OrdersCount"], reverse=True)[:5]
            heading = f"Топ продуктов · {country.name}\n{start:%d.%m.%Y}–{end:%d.%m.%Y}"
            lines = [
                f"{i}. {row['Name']} — {row['OrdersCount']:,} зак."
                for i, row in enumerate(products, 1)
            ]
            report = "\n".join([heading, *(lines or ["Нет данных за выбранный период."])])
    except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError, TypeError):
        report = "Не удалось загрузить данные. Попробуйте позже."
    await callback.message.answer(report)
