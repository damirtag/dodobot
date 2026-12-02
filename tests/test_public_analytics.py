import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.handlers.command.favorite import format_four_weeks
from src.handlers.keyboard import city, pizzeria
from src.models.basic import Pizzeria


class PublicAnalyticsTests(unittest.IsolatedAsyncioTestCase):
    def test_weekly_report_skips_current_week_and_preserves_missing_week(self):
        def week(start, end, revenue, count):
            return {"startDay": start, "endDay": end, "revenue": revenue, "count": count}

        data = {"countries": [{"countryId": 398, "unitId": 2, "weeks": [
            week("2026-10-26", "2026-11-01", 0, 10),
            week("2026-11-02", "2026-11-08", 100, 12),
            week("2026-11-16", "2026-11-22", 100, 12),
            week("2026-11-23", "2026-11-29", 150, 9),
            week("2026-11-30", "2026-12-06", 999, 99),
        ]}]}
        result = format_four_weeks(data, 398, 2, date(2026, 11, 30), "KZT")
        self.assertIn("— / +20.0%", result)
        self.assertIn("09.11.2026–15.11.2026  —", result)
        self.assertIn("+50.0% / -25.0%", result)
        self.assertNotIn("999", result)

    def test_sources_use_country_and_total(self):
        country = SimpleNamespace(id=398, name="Казахстан")
        rows = [{"countryId": 398, "value": {"totalCount": 24434, "ordersCountByMobile": 17733}}]
        report = city.format_order_sources(rows, country, date(2026, 11, 30))
        self.assertIn("30.11.2026", report)
        self.assertIn("17,733 (72.6%)", report)
        self.assertIn("Нет данных", city.format_order_sources([], country, date(2026, 11, 30)))

    async def test_product_period_callback_ranks_by_order_count(self):
        api = AsyncMock()
        api.get_countries.return_value = [SimpleNamespace(id=398, code="kz", name="Казахстан")]
        api.get_top_products_month.return_value = [
            {"Name": f"Product {count}", "OrdersCount": count} for count in range(1, 7)
        ]
        callback = SimpleNamespace(data="products_month_398", answer=AsyncMock(), message=AsyncMock())
        with patch.object(city, "dodo_api", api):
            await city.country_analytics(callback)
        report = callback.message.answer.await_args.args[0]
        self.assertIn("1. Product 6", report)
        self.assertNotIn("Product 1", report)

    async def test_flat_directory_coordinates_send_native_venue(self):
        unit = Pizzeria.model_validate({
            "Id": 2, "CountryId": 398, "Name": "Каскелен-1", "Address": "Толе би, 39А",
            "AddressDetails": {}, "CoordinateX": 76.61952, "CoordinateY": 43.201916,
        })
        api = AsyncMock()
        api.get_countries.return_value = [SimpleNamespace(id=398, code="kz")]
        api.get_pizzeria_details.return_value = unit
        callback = SimpleNamespace(data="venue_398_2", answer=AsyncMock(), message=AsyncMock())
        with patch.object(pizzeria, "dodo_api", api):
            await pizzeria.show_venue(callback)
        callback.message.answer_venue.assert_awaited_once_with(
            latitude=43.201916, longitude=76.61952, title=unit.name, address=unit.address,
        )
