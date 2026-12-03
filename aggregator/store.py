"""Archive on disk: one JSON file per day under data/, plus an index of seen ids.

The archive is committed to the repository by the GitHub Action, so it doubles
as a searchable history (and a dataset you can analyse later).
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path


class Store:
    def __init__(self, root: Path):
        self.root = root
        self.days_dir = root / "days"
        self.days_dir.mkdir(parents=True, exist_ok=True)
        self.seen_path = root / "seen.json"
        self.seen: dict[str, str] = (json.loads(self.seen_path.read_text("utf-8"))
                                     if self.seen_path.exists() else {})

    def day_path(self, d: str) -> Path:
        return self.days_dir / f"{d}.json"

    def load_day(self, d: str) -> dict:
        p = self.day_path(d)
        if p.exists():
            return json.loads(p.read_text("utf-8"))
        return {"date": d, "items": [], "errors": [], "run": {}}

    def save_day(self, day: dict) -> None:
        self.day_path(day["date"]).write_text(
            json.dumps(day, ensure_ascii=False, indent=1), "utf-8")

    def is_new(self, item_id: str) -> bool:
        return item_id not in self.seen

    def mark(self, item_id: str, d: str) -> None:
        self.seen.setdefault(item_id, d)

    def save_seen(self, keep_days: int = 120) -> None:
        cutoff = (date.today() - timedelta(days=keep_days)).isoformat()
        self.seen = {k: v for k, v in self.seen.items() if v >= cutoff}
        self.seen_path.write_text(json.dumps(self.seen, indent=0), "utf-8")

    def all_days(self) -> list[str]:
        return sorted((p.stem for p in self.days_dir.glob("*.json")), reverse=True)

    def recent_days(self, n: int) -> list[dict]:
        return [self.load_day(d) for d in self.all_days()[:n]]
