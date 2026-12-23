"""What the window remembers: the theme and the files opened last."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

RECENT = 8


@dataclass
class Settings:
    dark: bool = True
    recent: list[str] = field(default_factory=list)          # newest first

    def opened(self, path: Path) -> None:
        self.recent = [str(path), *(p for p in self.recent if p != str(path))][:RECENT]

    def forget(self, path: Path) -> None:
        self.recent = [p for p in self.recent if p != str(path)]


def config_path() -> Path:
    env = os.environ.get("DOCUMENT_DESK_CONFIG")
    return Path(env) if env else Path.home() / ".config" / "document-desk" / "settings.json"


def load() -> Settings:
    try:
        raw = json.loads(config_path().read_text(encoding="utf-8"))
        return Settings(bool(raw.get("dark", True)), [p for p in raw.get("recent", []) if isinstance(p, str)][:RECENT])
    except (OSError, ValueError, AttributeError, TypeError):
        return Settings()


def save(s: Settings) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(s), indent=2, ensure_ascii=False), encoding="utf-8")
