"""Weather: one fetch from Open-Meteo, read into a Reading; failures keep the last one."""

import asyncio
import json

import httpx
import pytest

from jikido.page import Header
from jikido.weather import Weather, glyph, params

HERE = Header(latitude=51.5, longitude=-0.1, units="imperial", timezone="Europe/London")
BODY = {
    "current": {"temperature_2m": 54.4, "weather_code": 2},
    "daily": {"temperature_2m_max": [61.2], "temperature_2m_min": [47.0]},
}


def run(weather: Weather) -> None:
    asyncio.run(weather.refresh())


def client(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler)


def test_params() -> None:
    assert params(HERE, (51.5, -0.1))["temperature_unit"] == "fahrenheit"
    assert params(Header(), (0.0, 0.0))["temperature_unit"] == "celsius"


def test_refresh_reads_open_meteo() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=BODY)

    weather = Weather(lambda: HERE, client(httpx.MockTransport(answer)))
    run(weather)
    assert weather.current is not None
    assert (weather.current.temperature, weather.current.sky) == (54.4, "partly cloudy")
    assert (weather.current.high, weather.current.low, weather.current.unit) == (61.2, 47.0, "°F")
    assert weather.current.where == (51.5, -0.1)
    assert seen[0].url.host == "api.open-meteo.com"


def test_failures_keep_the_last_reading() -> None:
    answers = iter(
        [
            httpx.Response(200, json=BODY),
            httpx.Response(500),
            httpx.Response(200, content=b"not json"),
            httpx.Response(200, json={"current": {}}),
            httpx.Response(200, json=[1, 2]),
        ]
    )
    weather = Weather(lambda: HERE, client(httpx.MockTransport(lambda _: next(answers))))
    run(weather)
    first = weather.current
    for _ in range(4):
        run(weather)
        assert weather.current == first


def test_no_location_clears() -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        raise AssertionError("no request without a location")

    weather = Weather(lambda: Header(), client(httpx.MockTransport(refuse)))
    weather.current = None
    run(weather)
    assert weather.current is None


def test_unknown_code_has_no_words() -> None:
    body = json.loads(json.dumps(BODY))
    body["current"]["weather_code"] = 42
    weather = Weather(
        lambda: HERE, client(httpx.MockTransport(lambda _: httpx.Response(200, json=body)))
    )
    run(weather)
    assert weather.current is not None and weather.current.sky == ""


def test_due_when_the_place_changes_or_the_reading_is_stale() -> None:
    now = [1000.0]
    header = [Header()]
    weather = Weather(
        lambda: header[0],
        client(httpx.MockTransport(lambda _: httpx.Response(200, json=BODY))),
        clock=lambda: now[0],
    )
    assert weather.due()
    run(weather)
    assert not weather.due()
    header[0] = HERE
    assert weather.due()
    run(weather)
    assert weather.current is not None and not weather.due()
    now[0] += 30 * 60
    assert weather.due()


@pytest.mark.parametrize(
    ("code", "day", "icon"),
    [
        (0, True, "weather-sunny"),
        (1, False, "weather-night"),
        (2, True, "weather-partly-cloudy"),
        (2, False, "weather-night-partly-cloudy"),
        (3, True, "weather-cloudy"),
        (45, True, "weather-fog"),
        (53, True, "weather-rainy"),
        (65, True, "weather-pouring"),
        (73, True, "weather-snowy"),
        (81, True, "weather-pouring"),
        (95, True, "weather-lightning-rainy"),
        (42, True, "weather-cloudy"),
    ],
)
def test_glyph(code: int, day: bool, icon: str) -> None:
    assert glyph(code, day) == icon
