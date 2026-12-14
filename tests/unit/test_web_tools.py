from datetime import date

import httpx

from app.tools.web_tools import get_exchange_rate, get_weather

TODAY = date(2026, 12, 13)


def mock(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def weather_handler(request):
    if "geocoding" in request.url.host:
        if request.url.params["name"] == "Nowhere":
            return httpx.Response(200, json={})
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "name": "Porto Alegre",
                        "admin1": "Rio Grande do Sul",
                        "latitude": -30.0,
                        "longitude": -51.2,
                        "timezone": "America/Sao_Paulo",
                    }
                ]
            },
        )
    return httpx.Response(
        200,
        json={
            "daily": {
                "time": ["2026-12-13", "2026-12-14"],
                "weather_code": [3, 61],
                "temperature_2m_min": [19.0, 18.2],
                "temperature_2m_max": [29.5, 24.1],
                "precipitation_probability_max": [10, 80],
            }
        },
    )


def test_weather_for_tomorrow():
    w = get_weather("Porto Alegre", "tomorrow", client=mock(weather_handler), today=TODAY)
    assert w["date"] == "2026-12-14" and w["summary"] == "light rain"
    assert w["temp_max_c"] == 24.1 and "Open-Meteo" in w["source"]


def test_weather_unknown_city_and_outage():
    assert "error" in get_weather("Nowhere", client=mock(weather_handler), today=TODAY)
    down = mock(lambda r: httpx.Response(503))
    assert "error" in get_weather("Porto Alegre", client=down, today=TODAY)


def test_exchange_rate_primary_then_fallback_then_error():
    def primary(request):
        return httpx.Response(
            200, json={"EURBRL": {"bid": "6.1957", "create_date": "2026-12-13 21:25:46"}}
        )

    r = get_exchange_rate("eur", client=mock(primary))
    assert r == {
        "pair": "EUR/BRL",
        "rate": 6.1957,
        "as_of": "2026-12-13 21:25:46",
        "source": "AwesomeAPI (economia.awesomeapi.com.br)",
    }

    def fallback(request):
        if "awesomeapi" in request.url.host:
            return httpx.Response(429, json={"status": 429})
        return httpx.Response(200, json={"date": "2026-12-11", "rates": {"BRL": 6.2078}})

    r = get_exchange_rate("EUR", client=mock(fallback))
    assert r["rate"] == 6.2078 and "Frankfurter" in r["source"]

    assert "error" in get_exchange_rate("EUR", client=mock(lambda r: httpx.Response(500)))
