"""Both formats are published: every field of every page.yaml and inventory model is in the docs."""

import inspect
import re
from pathlib import Path
from types import ModuleType

import pytest

from jikido import inventory, page

DOCS = Path(__file__).resolve().parent.parent / "docs"


def fields(module: ModuleType) -> set[str]:
    """Every field name of every strict model the module defines."""
    names: set[str] = set()
    for _, model in inspect.getmembers(module, inspect.isclass):
        if issubclass(model, page.Strict) and model.__module__ == module.__name__:
            names |= set(model.model_fields)
    return names


def documented(doc: str) -> set[str]:
    """Every name written in inline backticks in one format document."""
    text = (DOCS / doc).read_text(encoding="utf-8")
    return set(re.findall(r"(?<!`)`([^`\n]+)`(?!`)", text))


@pytest.mark.parametrize(
    ("module", "doc"), [(page, "page.md"), (inventory, "inventory.md")], ids=["page", "inventory"]
)
def test_every_field_is_documented(module: ModuleType, doc: str) -> None:
    found = fields(module)
    assert found, "no models found"
    assert sorted(found - documented(doc)) == []


def test_the_walk_finds_nested_models() -> None:
    assert {"message_every", "addresses", "where", "left"} <= fields(page) | fields(inventory)
