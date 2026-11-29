import os
from dataclasses import dataclass

from dotenv import load_dotenv


def _flag(name: str, default: bool = False) -> bool:
    fallback = "1" if default else "0"
    return os.getenv(name, fallback).strip().lower() in ("1", "true", "yes", "evet")


@dataclass(frozen=True)
class Settings:
    nvidia_api_key: str | None
    nvidia_model: str
    nvidia_base_url: str
    # Gizlilik: yerel ayrıştırıcı çözemezse cümleyi buluta göndermek için açık izin.
    cloud_fallback: bool


def load_settings() -> Settings:
    load_dotenv()
    return Settings(
        nvidia_api_key=os.getenv("NVIDIA_API_KEY"),
        nvidia_model=os.getenv("NVIDIA_MODEL", "minimaxai/minimax-m3.1-flash"),
        nvidia_base_url=os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"),
        cloud_fallback=_flag("CLOUD_FALLBACK", default=False),
    )
