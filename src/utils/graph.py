from math import isfinite

import matplotlib.pyplot as plt
import aiohttp, asyncio, time, json, os

from io import BytesIO
from dotenv import load_dotenv

load_dotenv()

EXCHANGE_API_URL = "https://api.exchangerate.host/live"
EXCHANGE_CACHE_FILE = "exchange_cache.json"
CACHE_DURATION = 86400

def _is_cache_valid() -> bool:
    if not os.path.exists(EXCHANGE_CACHE_FILE):
        return False
    cache_age = time.time() - os.path.getmtime(EXCHANGE_CACHE_FILE)
    return cache_age < CACHE_DURATION

async def fetch_currency_rates():
    if _is_cache_valid():
        with open(EXCHANGE_CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

    access_key = os.getenv("EXCHANGERATE_APIKEY")
    if not access_key:
        raise EnvironmentError("Missing EXCHANGERATE_APIKEY in .env")

    async with aiohttp.ClientSession() as session:
        async with session.get(EXCHANGE_API_URL, params={"access_key": access_key}, timeout=aiohttp.ClientTimeout(total=8)) as response:
            data = await response.json()

            if not data.get("success"):
                raise ValueError("❌ Currency API request failed")

            quotes = data.get("quotes", {})
            rates = {k[3:]: v for k, v in quotes.items()}  # 'USDKZT' → 'KZT': rate

            with open(EXCHANGE_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(rates, f)

            return rates

async def generate_revenue_chart(countries):
    try:
        currency_rates = await fetch_currency_rates()
    except (OSError, aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        currency_rates = {}
    unconverted = []
    country_names = []
    revenues_usd = []
    labels = []

    for country in countries:
        currency = country.currency.upper()
        rate = 1.0 if currency == "USD" else currency_rates.get(currency)
        if isinstance(rate, bool) or not isinstance(rate, (float, int)) or not isfinite(rate) or rate <= 0:
            unconverted.append(f"{country.countryCode.upper()}  {country.revenue:,} {currency}")
            continue
        revenue_in_usd = country.revenue / rate

        country_names.append(country.countryCode.upper())
        revenues_usd.append(revenue_in_usd)
        labels.append(f"{round(revenue_in_usd):,} USD")

    heights = ([6] if revenues_usd else []) + ([1 + 0.3 * len(unconverted)] if unconverted else [])
    fig, panels = plt.subplots(
        len(heights), 1, figsize=(10, sum(heights)), squeeze=False,
        gridspec_kw={"height_ratios": heights},
    )
    if revenues_usd:
        ax = panels[0, 0]
        ax.bar(country_names, revenues_usd, color='green')

        ax.set_title("Доход всех пиццерий Dodo за последний месяц (в USD)", fontsize=14, fontweight='bold')
        ax.set_xlabel("Страны", fontsize=12)
        ax.set_ylabel("Доход (USD)", fontsize=12)
        ax.grid(axis='y', linestyle='--', alpha=0.7)

        for i, usd in enumerate(revenues_usd):
            ax.text(i, usd, labels[i], ha='center', va='bottom', fontsize=10)

    if unconverted:
        ax = panels[-1, 0]
        ax.set_axis_off()
        ax.text(0, 1, "Выручка в исходной валюте (курс недоступен)\n" + "\n".join(unconverted),
                transform=ax.transAxes, va="top")

    buffer = BytesIO()
    plt.tight_layout()
    plt.savefig(buffer, format='png')
    buffer.seek(0)
    plt.close(fig)

    return buffer