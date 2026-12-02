import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.handlers.keyboard import city, pizzeria
from src.models.basic import City, Country, Pizzeria


class TrackingTests(unittest.IsolatedAsyncioTestCase):
    async def test_city_page_round_trip(self):
        units = [
            Pizzeria.model_validate(dict(Id=i, CountryId=1, Name="Town", Address=str(i), AddressDetails={}))
            for i in range(9)
        ]
        api = AsyncMock()
        api.get_countries.return_value = [Country(id=1, code="ru", name="Russia", currency="RUB")]
        api.get_cities.return_value = [City(id=2, uuid="city", name="Town")]
        api.get_pizzerias_by_name.return_value = units
        callback = SimpleNamespace(data="city_1_2", message=AsyncMock())
        with patch.object(city, "dodo_api", api):
            await city.show_city_pizzerias(callback)
            keyboard = callback.message.edit_text.await_args.kwargs["reply_markup"]
            callback.data = next(b.callback_data for row in keyboard.inline_keyboard for b in row if b.text == "➡️")
            await city.process_pizzeria_page(callback)
            keyboard = callback.message.edit_text.await_args.kwargs["reply_markup"]
            buttons = [b.callback_data for row in keyboard.inline_keyboard for b in row]
            self.assertIn("pizzeria_1_8", buttons)
            self.assertNotIn("pizzeria_1_0", buttons)
            api.get_pizzerias_by_name.assert_awaited_with("ru", "Town")

    async def test_confirmation_then_duplicate(self):
        async def sessions():
            yield object()

        callback = SimpleNamespace(data="confirm_track_1_2", from_user=SimpleNamespace(id=3), answer=AsyncMock())
        with patch.object(pizzeria.db_manager, "get_session", sessions), \
             patch.object(pizzeria, "get_user_subscriptions", new_callable=AsyncMock) as subscriptions, \
             patch.object(pizzeria, "add_subscription", new_callable=AsyncMock) as save, \
             patch.object(pizzeria, "render_pizzeria_details", new_callable=AsyncMock) as render:
            subscriptions.side_effect = [[], [SimpleNamespace(country_id=1, pizzeria_id=2)]]
            await pizzeria.handle_tracking_confirmation(callback)
            await pizzeria.handle_tracking_confirmation(callback)
            save.assert_awaited_once()
            render.assert_awaited_once_with(callback, "1", "2")
            self.assertEqual(callback.answer.await_count, 2)
