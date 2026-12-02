from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "pipeline.yaml"


@dataclass(frozen=True)
class Settings:
    raw: dict

    @property
    def source(self) -> dict:
        return self.raw["source"]

    @property
    def quality(self) -> dict:
        return self.raw["quality"]

    @property
    def http(self) -> dict:
        return self.raw["http"]

    def path(self, key: str) -> Path:
        p = PROJECT_ROOT / self.raw["paths"][key]
        p.mkdir(parents=True, exist_ok=True)
        return p


def load_settings(path: Path = DEFAULT_CONFIG) -> Settings:
    with open(path, encoding="utf-8") as fh:
        return Settings(yaml.safe_load(fh))


def rel(path: Path) -> str:
    """Path relative to the project root, for logs that end up in committed notebook output."""
    try:
        return Path(path).resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return Path(path).name


def get_logger(name: str) -> logging.Logger:
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s | %(message)s",
            datefmt="%H:%M:%S",
        )
    return logging.getLogger(name)
