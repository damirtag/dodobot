import aiohttp
import asyncio
import os

from aiocache import cached

from dotenv import load_dotenv
from typing import List, Optional

from src.models.basic import Country, City, Pizzeria, PizzeriaLite
from src.models.revenue import Revenue, CountryFinStatsResponse, CountryRevenue, CountriesRevenue
from src.models.employee import Employee



class DodoAPI:
    def __init__(self):
        load_dotenv()
        self.base_url = os.getenv("PUBLIC_API_URL")
        self.global_url = os.getenv("GLOBAL_API_URL")
        self.headers = {"Accept": "application/json"}
    
    @cached(ttl=360, key_builder=lambda self, f, country_code: f"pizzerias_base:{country_code}")
    async def _get_pizzerias_base(self, country_code: str) -> List[dict]:
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(f"{self.base_url}/{country_code}/api/v1/unitinfo/pizzerias", timeout=aiohttp.ClientTimeout(total=5)) as resp:
                if resp.status == 200:
                    return await resp.json()
                return []

    @cached(ttl=360, key_builder=lambda self, f, country_code, name: f"search_pizzerias:{country_code}:{name.lower()}")
    async def search_pizzerias_by_name(self, country_code: str, name: str) -> List[Pizzeria]:
        pizzerias_data = await self._get_pizzerias_base(country_code)
        return [
            Pizzeria(**pizzeria) 
            for pizzeria in pizzerias_data 
            if (name.lower() in pizzeria['Name'].lower()) or (name.lower() in pizzeria['Address'].lower())
        ]

    async def search_pizzerias(self, query: str) -> List[Pizzeria]:
        parts = query.split(maxsplit=1)
        if not parts:
            return []
        countries = await self.get_countries()
        first = parts[0].lower()
        if len(parts) == 2 and any(country.code.lower() == first for country in countries):
            return await self.search_pizzerias_by_name(first, parts[1])

        results = await asyncio.gather(
            *(self.search_pizzerias_by_name(country.code.lower(), query) for country in countries),
            return_exceptions=True,
        )
        return [pizzeria for result in results if isinstance(result, list) for pizzeria in result]

    @cached(ttl=360, key_builder=lambda self, f, country_code, name: f"pizzerias:{country_code}:{name.lower()}")
    async def get_pizzerias_by_name(self, country_code: str, name: str) -> List[Pizzeria]:
        pizzerias_data = await self._get_pizzerias_base(country_code)
        return [
            Pizzeria(**pizzeria) 
            for pizzeria in pizzerias_data 
            if (name.lower() in pizzeria['Name'].lower())
        ]

    @cached(ttl=120)
    async def get_total_revenue_last_month(self) -> List[CountriesRevenue]:
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(f"{self.global_url}revenue/monthes/last") as resp:
                data = await resp.json()
                countries = data.get("countries", [])
                data = [CountriesRevenue(**country) for country in countries]
                return data

    # Daily revenue
    # 
    async def get_daily_revenue(
            self, 
            country_id: int, 
            unit_id: int, 
            year: int, 
            month: int, 
            day: int
        ) -> Optional[List[CountryRevenue]]:
        url = f"{self.global_url}revenue/pizzeria/{country_id}/{unit_id}/daily/{year}/{month}/{day}"
        
        try:
            async with aiohttp.ClientSession(headers=self.headers) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=8)) as response:
                    if response.status != 200:
                        print(f"Failed to fetch revenue data: {response.status} - {await response.text()}")
                        return None
                    
                    data = await response.json()
                    countries = data.get('countries', [])

                    revenue_data = [CountryRevenue(**country) for country in countries]
                    
                    return revenue_data
        except Exception as e:
            print(f"An error occurred: {e}")
            return None


    @cached(ttl=3600)
    async def get_countries(self) -> List[Country]:
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(f"{self.global_url}countries/list", timeout=aiohttp.ClientTimeout(total=8)) as resp:
                data = await resp.json()
                return [Country.model_validate(country) for country in data["countries"]]
    
    @cached(ttl=3600)
    async def get_cities(self, country_code) -> List[City]:
        
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(f"{self.base_url}/{country_code}/api/v1/GetLocalities") as resp:
                data = await resp.json()
                cities = [
                    City(
                        id=city['Id'],
                        uuid=city['UUId'],
                        name=city['Name']
                    )
                    for city in data
                ]


                return cities
    
    async def get_country_stats(self, country_code: str) -> CountryFinStatsResponse:
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(f"{self.base_url}/{country_code}/api/v1/FinancialMetrics") as resp:
                data = await resp.json()
                # print(data)
                return CountryFinStatsResponse(**data['response'])

    @cached(ttl=3600)
    async def get_pizzerias(self, country_id: int) -> List[Pizzeria]:

        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(f"{self.global_url}pizzerias/all/{country_id}") as resp:
                data = await resp.json()

                for country in data["countries"]:
                    if country["countryId"] == country_id:
                        pizzerias = [PizzeriaLite.model_validate(pizzeria) for pizzeria in country["pizzerias"]]

                        return pizzerias

                return []
            
    @cached(ttl=360)
    async def get_pizzeria_details(self, id: int, country_code: str) -> Pizzeria:

        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(f"{self.base_url}/{country_code}/api/v1/unitinfo/{id}") as resp:
                data = await resp.json()
                pizzeria = Pizzeria(**data)

                return pizzeria
            
    @cached(ttl=360)
    async def get_pizzeria_details_global(self, country_id, pizzeria_id):
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(f"{self.global_url}pizzerias/unit/{country_id}/{pizzeria_id}") as resp:
                data = await resp.json()
                pizzeria = data['countries']

                return pizzeria
    
    async def get_pizzeria_stats(self, country_id: int, pizzeria_id: int) -> tuple[Revenue, Revenue, float]:
        async with aiohttp.ClientSession(headers=self.headers) as session:
            yesterday_resp, today_resp, month_resp = await asyncio.gather(
                session.get(f"{self.global_url}revenue/pizzeria/{country_id}/{pizzeria_id}/yesterday"),
                session.get(f"{self.global_url}revenue/pizzeria/{country_id}/{pizzeria_id}/today"),
                session.get(f"{self.global_url}revenue/pizzeria/{country_id}/{pizzeria_id}/monthes/last")
            )
            
            yesterday_data = await yesterday_resp.json()
            today_data = await today_resp.json()
            month_data = await month_resp.json()

            yesterday_revenue = Revenue.model_validate(yesterday_data["countries"][0])
            today_revenue = Revenue.model_validate(today_data["countries"][0])
            month_revenue = month_data['countries'][0]['monthes'][0]['revenue']

            return today_revenue, yesterday_revenue, month_revenue

    async def _analytics_json(self, url, params=None):
        async with aiohttp.ClientSession(
            headers=self.headers, timeout=aiohttp.ClientTimeout(total=8)
        ) as session:
            async with session.get(url, params=params) as response:
                response.raise_for_status()
                return await response.json()

    @cached(ttl=600)
    async def get_weekly_history(self, country_id, unit_id, first_year, last_year):
        return await self._analytics_json(
            f"{self.global_url}revenue/pizzeria/{country_id}/{unit_id}/week/history/{first_year}/{last_year}"
        )

    @cached(ttl=600)
    async def get_order_sources(self, day):
        return await self._analytics_json(
            f"{self.global_url}orders/countBySource/{day.year}/{day.month}/{day.day}"
        )

    @cached(ttl=3600)
    async def get_top_products_month(self, country_code: str, start_date: str, end_date: str):
        return await self._analytics_json(
            f"{self.base_url}/{country_code}/api/v1/products/top",
            params={"start": start_date, "end": end_date},
        )

    # Employees
    # https://publicapi.dodois.io/{country_code}/api/v1/AllEmployeesOnShift/{unitid}
    @cached(ttl=4600)
    async def get_employee_onshift(self, country_code: str, unitid: int) -> List[Employee]:
        async with aiohttp.ClientSession(headers=self.headers) as session:
            async with session.get(f"{self.base_url}/{country_code}/api/v1/EmployeesOnShift/{unitid}") as resp:
                data = await resp.json()
                emp = [
                    Employee(
                        **employees
                    )
                    for employees in data
                ]


                return emp