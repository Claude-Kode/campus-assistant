"""把 12-17 数据结构答辩的时间补上."""

from __future__ import annotations

import json
from pathlib import Path

from campus.config import DATA_DIR

PATH = DATA_DIR / "calendar.json"
data = json.loads(PATH.read_text(encoding="utf-8"))

changed = 0
for event in data["events"]:
    if "数据结构综合设计" in (event.get("title") or "") and "答辩" in (event.get("title") or ""):
        event["start"] = "14:00"
        event["end"] = "17:40"
        event["place"] = ""
        changed += 1
        print("updated", event)

from campus.data import agenda

agenda.save(data)
print("changed:", changed)
