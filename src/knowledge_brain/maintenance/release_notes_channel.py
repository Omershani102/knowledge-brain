"""The mock release-notes channel (src/knowledge_brain/maintenance/spec.md T-6, requirement M-2).

The brief's changes come as a CSV file; a real channel posts them over time. This
module plays the channel: it releases the changes one per interval, by publish date,
counting from when the app started.
"""

import csv
from datetime import UTC, datetime
from pathlib import Path

from knowledge_brain.maintenance.receive_changes import ProductChange


def read_release_notes_file(csv_path: Path) -> list[ProductChange]:
    """All changes in the file, oldest first by published_at (not by ID: CHG-004 comes before CHG-003)."""
    with csv_path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    changes = [
        ProductChange(
            id=row["change_id"],
            source="channel",
            published_at=datetime.fromisoformat(row["published_at"]).replace(tzinfo=UTC),
            title=row["title"],
            change_type=row["change_type"],  # type: ignore[arg-type]  # pydantic checks the value
            plans_affected=row["plans_affected"].split(";"),  # type: ignore[arg-type]
            description=row["description"],
        )
        for row in rows
    ]
    return sorted(changes, key=lambda change: change.published_at)


def published_so_far(
    changes: list[ProductChange], started_at: datetime, now: datetime, interval_seconds: int
) -> list[ProductChange]:
    """The changes "published so far": the first at start, then one more every interval."""
    elapsed = (now - started_at).total_seconds()
    if elapsed < 0:
        return []
    count = int(elapsed // interval_seconds) + 1
    return changes[:count]
