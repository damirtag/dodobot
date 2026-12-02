import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.handlers.keyboard import city
from src.utils.paginate import paginate_keyboard


class CountryDescriptionTests(unittest.IsolatedAsyncioTestCase):
    async def test_pizza_summary_ranks_recognized_pizzas(self):
        products = [
            {"Name": "Coca-Cola", "OrdersCount": 200},
            {"Name": "Пепперони", "OrdersCount": 90},
            {"Name": "Сырная", "OrdersCount": 150},
        ]
        with patch.object(city.dodo_api, "get_top_products_month", AsyncMock(return_value=products)):
            summary = await city.country_pizza_summary("kz")
        self.assertNotIn("Coca-Cola", summary)
        self.assertLess(summary.index("Сырная — 150"), summary.index("Пепперони — 90"))

    def test_back_to_countries_has_its_own_bottom_row(self):
        cities = [SimpleNamespace(id=i, name=str(i)) for i in range(17)]
        keyboard = paginate_keyboard(cities, 1, "city_398").inline_keyboard
        self.assertEqual([button.callback_data for button in keyboard[-2]], [
            "page_city_398_0", "page_city_398_2",
        ])
        self.assertEqual([button.callback_data for button in keyboard[-1]], ["back_to_countries"])
