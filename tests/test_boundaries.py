"""The package boundaries (D-28): which package may import which.

core imports nothing of ours; maintenance and support_agent import only core, never each
other; app wires them together. Checked by reading every file's imports, so a line that
crosses a boundary fails here instead of slowly mixing the two sides.
"""

import ast
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parent.parent / "src" / "knowledge_brain"

# Which of our packages each package may import (besides itself).
ALLOWED = {
    "core": set(),
    "maintenance": {"core"},
    "support_agent": {"core"},
    "app": {"core", "maintenance", "support_agent"},
}


def our_imports(path: Path) -> set[str]:
    """The top-level packages of ours a file imports, e.g. {'core'} for `from knowledge_brain.core.db import ...`."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
        if isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        for name in names:
            parts = name.split(".")
            if parts[0] == "knowledge_brain" and len(parts) > 1:
                found.add(parts[1])
    return found


@pytest.mark.parametrize("package", sorted(ALLOWED))
def test_a_package_imports_only_what_it_may(package: str) -> None:
    crossings = {
        str(path.relative_to(PACKAGE)): sorted(our_imports(path) - ALLOWED[package] - {package})
        for path in (PACKAGE / package).rglob("*.py")
    }
    assert {file: bad for file, bad in crossings.items() if bad} == {}


def test_every_module_is_in_one_of_the_four_packages() -> None:
    loose = [p.name for p in PACKAGE.glob("*.py") if p.name != "__init__.py"]
    assert loose == []
    assert {p.name for p in PACKAGE.iterdir() if p.is_dir() and not p.name.startswith("__")} == set(ALLOWED)


def test_ui_27_the_app_package_holds_no_sql() -> None:
    """src/knowledge_brain/app/spec.md UT-1: app/ only turns HTTP into calls; every query lives in core or maintenance."""
    sql = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE)\b")
    found = [str(p.relative_to(PACKAGE)) for p in (PACKAGE / "app").rglob("*.py") if sql.search(p.read_text(encoding="utf-8"))]
    assert found == []
