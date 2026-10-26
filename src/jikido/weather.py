"""Weather from Open-Meteo, fetched by the server every half hour so the browser never calls out.

The location comes from `page.yaml`, read every minute: a new place or new units fetch at once.
A failed fetch keeps the last good reading.
"""

import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from jikido.page import Header

API = "https://api.open-meteo.com/v1/forecast"
INTERVAL_SECONDS = 30 * 60
CHECK_SECONDS = 60

# WMO weather interpretation codes, as Open-Meteo documents them.
CODES: dict[int, str] = {
    0: "clear",
    1: "mostly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    56: "freezing drizzle",
    57: "freezing drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    66: "freezing rain",
    67: "freezing rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow grains",
    80: "showers",
    81: "showers",
    82: "heavy showers",
    85: "snow showers",
    86: "snow showers",
    95: "thunderstorm",
    96: "thunderstorm, hail",
    99: "thunderstorm, hail",
}


def glyph(code: int, day: bool) -> str:
    """The MDI weather icon for a WMO code."""
    if code in (0, 1):
        return "weather-sunny" if day else "weather-night"
    if code == 2:
        return "weather-partly-cloudy" if day else "weather-night-partly-cloudy"
    if code == 3:
        return "weather-cloudy"
    if code in (45, 48):
        return "weather-fog"
    if code in (65, 80, 81, 82):
        return "weather-pouring"
    if 51 <= code <= 67:
        return "weather-rainy"
    if 71 <= code <= 86:
        return "weather-snowy"
    if code >= 95:
        return "weather-lightning-rainy"
    return "weather-cloudy"


@dataclass(frozen=True)
class Reading:
    temperature: float
    high: float
    low: float
    sky: str
    unit: str
    where: tuple[float, float]
    icon: str = "weather-cloudy"


def params(header: Header, where: tuple[float, float]) -> dict[str, str | float]:
    imperial = header.units == "imperial"
    return {
        "latitude": where[0],
        "longitude": where[1],
        "current": "temperature_2m,weather_code,is_day",
        "daily": "temperature_2m_max,temperature_2m_min",
        "temperature_unit": "fahrenheit" if imperial else "celsius",
        "timezone": header.timezone,
        "forecast_days": 1,
    }


def read(body: object, header: Header, where: tuple[float, float]) -> Reading:
    """A Reading from Open-Meteo's JSON; KeyError, TypeError or IndexError if it is not one."""
    if not isinstance(body, dict):
        raise TypeError("expected a JSON object")
    current, daily = body["current"], body["daily"]
    code = int(current["weather_code"])
    return Reading(
        temperature=float(current["temperature_2m"]),
        high=float(daily["temperature_2m_max"][0]),
        low=float(daily["temperature_2m_min"][0]),
        sky=CODES.get(code, ""),
        unit="°F" if header.units == "imperial" else "°C",
        where=where,
        icon=glyph(code, bool(current.get("is_day", 1))),
    )


class Weather:
    """The current reading, refreshed by `run()` from wherever `page.yaml` says."""

    def __init__(
        self,
        header: Callable[[], Header],
        client: httpx.AsyncClient,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.header = header
        self.client = client
        self.clock = clock
        self.current: Reading | None = None
        self._asked: tuple[object, ...] | None = None
        self._asked_at = 0.0

    def due(self) -> bool:
        """A fetch is due when the place, units or zone changed, or the last ask is stale."""
        header = self.header()
        asked = (header.latitude, header.longitude, header.units, header.timezone)
        return asked != self._asked or self.clock() - self._asked_at >= INTERVAL_SECONDS

    async def refresh(self) -> None:
        """Fetch once. No location clears the reading; a failure keeps the last one."""
        header = self.header()
        self._asked = (header.latitude, header.longitude, header.units, header.timezone)
        self._asked_at = self.clock()
        if header.latitude is None or header.longitude is None:
            self.current = None
            return
        where = (header.latitude, header.longitude)
        try:
            response = await self.client.get(API, params=params(header, where), timeout=10)
            response.raise_for_status()
            self.current = read(response.json(), header, where)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
            return

    async def run(
        self,
    ) -> None:  # pragma: no cover - an endless loop; due() and refresh() are tested
        while True:
            with contextlib.suppress(Exception):
                if self.due():
                    await self.refresh()
            await asyncio.sleep(CHECK_SECONDS)
