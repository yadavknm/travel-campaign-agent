import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = field(repr=False)
    chat_model: str
    embedding_model: str


def load_settings(env_path: Path) -> Settings:
    values = dotenv_values(env_path, encoding='utf-8-sig', interpolate=False)

    def setting(name: str, default: str = '') -> str:
        return (values.get(name) or '').strip() or os.environ.get(name, '').strip() or default

    return Settings(
        openai_api_key=setting('OPENAI_API_KEY'),
        chat_model=setting('TRAVEL_CHAT_MODEL', 'gpt-6.1-terra'),
        embedding_model=setting('TRAVEL_EMBEDDING_MODEL', 'text-embedding-3-small'),
    )
