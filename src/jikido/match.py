"""The bar's matching rule, for `?q=`. `static/bar.js` holds the same rule for the browser.

Exact title, then title prefix, then substring, ignoring case; ties by title, then key. No ranking
by use: Enter opens the top match before you look at it, so the top match must not drift.
Both implementations run against `tests/match_cases.json`.
"""

from collections.abc import Iterable
from urllib.parse import quote_plus

from jikido.items import Item


def rank(items: Iterable[Item], query: str) -> list[Item]:
    """Launchable items matching query, best first."""
    needle = query.strip().lower()
    if not needle:
        return []
    tiers: list[list[Item]] = [[], [], []]
    for item in items:
        if item.url is None:
            continue
        title = item.title.lower()
        if title == needle:
            tiers[0].append(item)
        elif title.startswith(needle):
            tiers[1].append(item)
        elif needle in title:
            tiers[2].append(item)
    return [item for tier in tiers for item in sorted(tier, key=lambda i: (i.title.lower(), i.key))]


def resolve(items: Iterable[Item], query: str, search: str | None) -> str | None:
    """Where Enter goes: the top match, else the search URL; `!` goes straight to search."""
    text = query.strip()
    if not text:
        return None
    if not text.startswith("!"):
        ranked = rank(items, text)
        if ranked:
            return ranked[0].url
    if search is None:
        return None
    return search.replace("{query}", quote_plus(text))
