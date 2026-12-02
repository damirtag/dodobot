import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.handlers.admin import users
from src.handlers.command import favorite, search
from src.services.dodo_api import DodoAPI
from src.utils import graph


class RequestedFixesTests(unittest.IsolatedAsyncioTestCase):
    async def test_exchange_chart_keeps_unconverted_revenue_separate(self):
        countries = [
            SimpleNamespace(countryCode="ru", currency="RUB", revenue=200),
            SimpleNamespace(countryCode="kz", currency="KZT", revenue=500),
        ]
        for rates, expected_bars in [({"RUB": 2, "KZT": 0}, [100]), ({}, [])]:
            figures = []
            subplots = graph.plt.subplots

            def capture(*args, **kwargs):
                figure, axes = subplots(*args, **kwargs)
                figures.append(figure)
                return figure, axes

            with patch.object(graph, "fetch_currency_rates", AsyncMock(return_value=rates)), \
                 patch.object(graph.plt, "subplots", side_effect=capture):
                image = await graph.generate_revenue_chart(countries)
            self.assertTrue(image.getvalue().startswith(b"\x89PNG"))
            axes = figures[0].axes
            self.assertEqual([bar.get_height() for ax in axes for bar in ax.patches], expected_bars)
            self.assertIn("KZ  500 KZT", axes[-1].texts[0].get_text())

    async def test_search_uses_each_results_country(self):
        api = DodoAPI()
        countries = [SimpleNamespace(code=code) for code in ("ru", "kz")]
        matches = [
            [SimpleNamespace(id=1, country_id=country_id, name="Town", address="Street")]
            for country_id in (10, 20)
        ]
        message = SimpleNamespace(text="/search Town", answer=AsyncMock())
        with patch.object(api, "get_countries", AsyncMock(return_value=countries)), \
             patch.object(api, "search_pizzerias_by_name", AsyncMock(side_effect=matches)), \
             patch.object(search, "dodo_api", api):
            await search.handle_pizzeria_search(message)
        keyboard = message.answer.await_args.kwargs["reply_markup"].inline_keyboard
        self.assertEqual([row[0].callback_data for row in keyboard], ["pizzeria_10_1", "pizzeria_20_1"])

    async def test_week_preserves_real_zero_and_missing_days(self):
        async def sessions():
            yield object()

        user = SimpleNamespace(is_active=True, country_id=10, pizzeria_id=20)
        day = [SimpleNamespace(countryId=10, metrics=[SimpleNamespace(unitId=20, revenue=0, count=0)])]
        api = AsyncMock()
        api.get_countries.return_value = [SimpleNamespace(id=10, currency="KZT")]
        api.get_daily_revenue.side_effect = [None, day, [], None, None, None, None]
        callback = SimpleNamespace(from_user=SimpleNamespace(id=1), answer=AsyncMock(), message=AsyncMock())
        with patch.object(favorite.db_manager, "get_session", sessions), \
             patch.object(favorite, "get_user", AsyncMock(return_value=user)), \
             patch.object(favorite, "dodo_api", api):
            await favorite.favorite_week(callback)
        lines = callback.message.answer.await_args.args[0].splitlines()
        self.assertEqual(len(lines), 8)
        self.assertIn("0.00 KZT · 0", lines[2])
        self.assertEqual(sum(line.endswith("—") for line in lines), 6)

    async def test_admin_list_displays_telegram_name_and_falls_back_to_id(self):
        from src.database.models.User import User

        bot = AsyncMock()
        bot.get_chat.side_effect = [SimpleNamespace(full_name="First Last"), None]
        markup = await users.user_keyboard(bot, [User(telegram_id=123), User(telegram_id=456)], 0)
        self.assertEqual([button.text for button in markup.inline_keyboard[0]], ["First Last", "456"])
