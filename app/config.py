"""Runtime settings read from the environment (see .env.example)."""

import os
from dataclasses import dataclass, field

# OpenAI-compatible endpoints for each supported provider.
PROVIDER_BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "openai": "https://api.openai.com/v1/",
    "anthropic": "https://api.anthropic.com/v1/",
    "groq": "https://api.groq.com/openai/v1/",
    "openrouter": "https://openrouter.ai/api/v1/",
}


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key: str
    model: str

    @property
    def base_url(self) -> str:
        return PROVIDER_BASE_URLS[self.name]


@dataclass(frozen=True)
class Settings:
    providers: list[ProviderConfig] = field(default_factory=list)
    tavily_api_key: str = ""
    log_hmac_secret: str = "change-me"
    db_path: str = "data/app.sqlite"
    index_dir: str = "data/index"

    @property
    def mode(self) -> str:
        """`full` when at least one LLM provider is configured, else `degraded`."""
        return "full" if self.providers else "degraded"


def _provider(prefix: str) -> ProviderConfig | None:
    name = os.getenv(f"{prefix}_PROVIDER", "").strip().lower()
    key = os.getenv(f"{prefix}_API_KEY", "").strip()
    model = os.getenv(f"{prefix}_MODEL", "").strip()
    if not (name and key and model):
        return None
    if name not in PROVIDER_BASE_URLS:
        options = sorted(PROVIDER_BASE_URLS)
        raise ValueError(f"Unknown {prefix}_PROVIDER '{name}'. Use one of {options}")
    return ProviderConfig(name=name, api_key=key, model=model)


def load_settings() -> Settings:
    providers = [p for p in (_provider("LLM"), _provider("LLM_FALLBACK")) if p]
    return Settings(
        providers=providers,
        tavily_api_key=os.getenv("TAVILY_API_KEY", ""),
        log_hmac_secret=os.getenv("LOG_HMAC_SECRET", "change-me"),
        db_path=os.getenv("DB_PATH", "data/app.sqlite"),
        index_dir=os.getenv("INDEX_DIR", "data/index"),
    )
