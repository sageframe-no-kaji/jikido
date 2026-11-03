"""The matching rule: Python for `?q=`, JavaScript for the bar, one case table for both."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from jikido.items import DeviceEntry, Item
from jikido.match import rank, rank_devices, resolve

ROOT = Path(__file__).resolve().parents[1]
TABLE: dict[str, Any] = json.loads((ROOT / "tests" / "match_cases.json").read_text())
ITEMS = [Item(**item) for item in TABLE["items"]]
DEVICES = [DeviceEntry(**device) for device in TABLE["devices"]]
CASES = TABLE["cases"]


def ranked_keys(query: str) -> list[str]:
    """The case table's ranking: devices after `@`, items otherwise."""
    if query.strip().startswith("@"):
        return [device.key for device in rank_devices(DEVICES, query.strip()[1:])]
    return [item.key for item in rank(ITEMS, query)]


@pytest.mark.parametrize("case", CASES, ids=[repr(c["query"]) for c in CASES])
def test_python_rule(case: dict[str, Any]) -> None:
    assert ranked_keys(case["query"]) == case["rank"]
    assert resolve(ITEMS, case["query"], TABLE["search"], DEVICES) == case["resolve"]


def test_devices_need_the_at() -> None:
    """Without `@` no device matches, even one whose title is the query."""
    assert rank(ITEMS, "printer") == []
    assert resolve(ITEMS, "printer", TABLE["search"], DEVICES) == (
        "https://search.example.net/search?q=printer"
    )
    assert resolve(ITEMS, "@printer", TABLE["search"]) is None


def test_no_search_configured() -> None:
    assert resolve(ITEMS, "nothing like it", None) is None
    assert resolve(ITEMS, "ama", None) == "https://www.example.com/vine"


# Runs wherever node is installed (the practitioner's machine); skipped elsewhere.
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_javascript_rule_agrees() -> None:
    script = """
    const { rank, rankDevices, resolve } = require(process.argv[1]);
    const table = require(process.argv[2]);
    const out = table.cases.map((c) => {
      const text = c.query.trim();
      const ranked = text.startsWith("@")
        ? rankDevices(table.devices, text.slice(1))
        : rank(table.items, c.query);
      return {
        rank: ranked.map((i) => i.key),
        resolve: resolve(table.items, c.query, table.search, table.devices),
      };
    });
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
