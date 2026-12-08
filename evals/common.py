"""What every eval script shares: its cost from the call log, a hand-written change, and the report file."""

from datetime import UTC, datetime
from pathlib import Path

from knowledge_brain.core.db import connect
from knowledge_brain.maintenance.changes import ChangeType, ProductChange

RESULTS = Path(__file__).parent / "results"


def cost_since(started: datetime, step: str, prefix: bool = False) -> tuple[float, int]:
    """Dollars and calls logged since `started` for this eval's step (or every step starting with it)."""
    condition = "step LIKE %s" if prefix else "step = %s"
    with connect() as conn:
        row = conn.execute(
            "SELECT coalesce(sum(cost_usd), 0) AS cost, count(*) AS calls FROM model_calls "
            f"WHERE {condition} AND created_at >= %s",
            (f"{step}%" if prefix else step, started),
        ).fetchone()
    assert row is not None
    return float(row["cost"]), int(row["calls"])


def make_change(
    change_id: str,
    title: str,
    plans: list[str],
    description: str,
    change_type: ChangeType = "update",
    published: datetime = datetime(2026, 12, 1, tzinfo=UTC),
) -> ProductChange:
    """A change written for an eval, entered as if by hand."""
    return ProductChange(
        id=change_id, source="manual", published_at=published, title=title,
        change_type=change_type, plans_affected=plans, description=description,  # type: ignore[arg-type]
    )


def write_report(name: str, text: str) -> None:
    """Save a run's report under evals/results/, so the last result is kept."""
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / name).write_text(text + "\n", encoding="utf-8")
