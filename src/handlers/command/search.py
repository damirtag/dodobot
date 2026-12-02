from aiogram import Router, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from src.services.dodo_api import DodoAPI

router = Router()
dodo_api = DodoAPI()

@router.message(Command("search"))
async def handle_pizzeria_search(message: types.Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Укажите город, название или адрес пиццерии. Пример: /search Томск")
        return

    search_query = parts[1].strip()
    pizzerias = await dodo_api.search_pizzerias(search_query)

    if pizzerias:
        keyboard = []
        
        for pizzeria in pizzerias[:50]:
            keyboard_text = f'{pizzeria.name} ({pizzeria.address})'
            keyboard.append([
                InlineKeyboardButton(
                    text=keyboard_text,
                    callback_data=f"pizzeria_{pizzeria.country_id}_{pizzeria.id}"
                )
            ])

        hint = "\nПоказаны первые 50. Уточните запрос для остальных." if len(pizzerias) > 50 else ""
        await message.answer(
            f"Нашли пиццерии, которые соответствуют запросу '{search_query}':{hint}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
        )
    else:
        await message.answer(f"Извините, пиццерий по запросу '{search_query}' не найдено.")
