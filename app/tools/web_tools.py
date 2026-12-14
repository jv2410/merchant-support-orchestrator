"""General-purpose web tools used by the Knowledge agent for non-Getnet questions.

Direct keyless APIs for weather and exchange rates (deterministic in a demo),
general web search as a fallback. Failures return `{"error": ...}`; the agent
says the data is unavailable instead of guessing.
"""

from datetime import date, timedelta

import httpx

from app import clock

TIMEOUT = 8.0

WMO_CODES = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    80: "rain showers",
    81: "rain showers",
    82: "violent rain showers",
    95: "thunderstorm",
    96: "thunderstorm with hail",
    99: "thunderstorm with hail",
}


def _client(client: httpx.Client | None) -> httpx.Client:
    return client or httpx.Client(timeout=TIMEOUT)


def _get(http: httpx.Client, url: str, attempts: int = 2, **kwargs) -> httpx.Response:
    """GET with one retry on network errors and 5xx/429 (public APIs blip)."""
    for attempt in range(attempts):
        try:
            resp = http.get(url, **kwargs)
            if resp.status_code < 500 and resp.status_code != 429:
                return resp.raise_for_status()
        except httpx.HTTPError:
            if attempt == attempts - 1:
                raise
    resp.raise_for_status()
    return resp


def get_weather(
    city: str,
    day: str = "tomorrow",
    *,
    client: httpx.Client | None = None,
    today: date | None = None,
) -> dict:
    """Daily forecast for `city` on `day` ('today', 'tomorrow' or YYYY-MM-DD) from Open-Meteo."""
    today = today or clock.today()
    target = {"today": today, "tomorrow": today + timedelta(days=1)}.get(day.lower())
    try:
        target = target or date.fromisoformat(day)
    except ValueError:
        target = today + timedelta(days=1)
    http = _client(client)
    try:
        geo = _get(
            http,
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "pt"},
        ).json()
        if not geo.get("results"):
            return {"error": f"city '{city}' not found"}
        place = geo["results"][0]
        forecast = _get(
            http,
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "daily": "temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max,weather_code",
                "timezone": place.get("timezone", "auto"),
                "forecast_days": 7,
            },
        ).json()["daily"]
        i = forecast["time"].index(target.isoformat())
    except (httpx.HTTPError, KeyError, ValueError):
        return {"error": "weather service unavailable or date outside the 7-day forecast"}
    return {
        "city": f"{place['name']}, {place.get('admin1', '')}".strip(", "),
        "date": target.isoformat(),
        "summary": WMO_CODES.get(forecast["weather_code"][i], "unknown"),
        "temp_min_c": forecast["temperature_2m_min"][i],
        "temp_max_c": forecast["temperature_2m_max"][i],
        "precipitation_probability_pct": forecast["precipitation_probability_max"][i],
        "source": "Open-Meteo (open-meteo.com)",
    }


def get_exchange_rate(
    currency: str, base: str = "BRL", *, client: httpx.Client | None = None
) -> dict:
    """Latest `currency`→`base` rate: AwesomeAPI first, Frankfurter (ECB) as fallback."""
    currency, base = currency.upper()[:3], base.upper()[:3]
    http = _client(client)
    try:
        data = _get(http, f"https://economia.awesomeapi.com.br/json/last/{currency}-{base}").json()
        quote = data[f"{currency}{base}"]
        return {
            "pair": f"{currency}/{base}",
            "rate": float(quote["bid"]),
            "as_of": quote["create_date"],
            "source": "AwesomeAPI (economia.awesomeapi.com.br)",
        }
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        pass
    try:
        data = _get(
            http,
            "https://api.frankfurter.dev/v1/latest",
            params={"base": currency, "symbols": base},
            follow_redirects=True,
        ).json()
        return {
            "pair": f"{currency}/{base}",
            "rate": float(data["rates"][base]),
            "as_of": data["date"],
            "source": "Frankfurter / European Central Bank (frankfurter.dev)",
        }
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return {"error": "exchange rate services unavailable"}


def web_search(query: str, *, tavily_api_key: str = "", max_results: int = 3) -> dict:
    """General web search: Tavily when a key is set, else DuckDuckGo (ddgs)."""
    try:
        if tavily_api_key:
            from tavily import TavilyClient

            hits = TavilyClient(api_key=tavily_api_key).search(query, max_results=max_results)
            results = [
                {"title": h["title"], "url": h["url"], "snippet": h["content"][:400]}
                for h in hits.get("results", [])
            ]
            source = "Tavily"
        else:
            from ddgs import DDGS

            results = [
                {"title": h["title"], "url": h["href"], "snippet": h["body"][:400]}
                for h in DDGS().text(query, max_results=max_results)
            ]
            source = "DuckDuckGo"
    except Exception:  # third-party search libraries raise many error types
        return {"error": "web search unavailable"}
    return {"query": query, "results": results, "source": source}
