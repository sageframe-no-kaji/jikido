"""The matching rule: Python for `?q=`, JavaScript for the bar, one case table for both."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from jikido.items import Item
from jikido.match import rank, resolve

ROOT = Path(__file__).resolve().parents[1]
TABLE: dict[str, Any] = json.loads((ROOT / "tests" / "match_cases.json").read_text())
ITEMS = [Item(**item) for item in TABLE["items"]]
CASES = TABLE["cases"]


@pytest.mark.parametrize("case", CASES, ids=[repr(c["query"]) for c in CASES])
def test_python_rule(case: dict[str, Any]) -> None:
    assert [item.key for item in rank(ITEMS, case["query"])] == case["rank"]
    assert resolve(ITEMS, case["query"], TABLE["search"]) == case["resolve"]


def test_no_search_configured() -> None:
    assert resolve(ITEMS, "nothing like it", None) is None
    assert resolve(ITEMS, "ama", None) == "https://www.example.com/vine"


# Runs wherever node is installed (the practitioner's machine); skipped elsewhere.
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_javascript_rule_agrees() -> None:
    script = """
    const { rank, resolve } = require(process.argv[1]);
    const table = require(process.argv[2]);
    const out = table.cases.map((c) => ({
      rank: rank(table.items, c.query).map((i) => i.key),
      resolve: resolve(table.items, c.query, table.search),
    }));
    out.push({ resolve: resolve(table.items, "nothing like it", "") });
    process.stdout.write(JSON.stringify(out));
    """
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(ROOT / "src" / "jikido" / "static" / "bar.js"),
            str(ROOT / "tests" / "match_cases.json"),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    *got, no_search = json.loads(result.stdout)
    assert got == [{"rank": c["rank"], "resolve": c["resolve"]} for c in CASES]
    assert no_search == {"resolve": None}
