"""The bar's matching rule, for `?q=`. `static/bar.js` holds the same rule for the browser.

Exact title, then title prefix, then substring, ignoring case; ties by title, then key. No ranking
by use: Enter opens the top match before you look at it, so the top match must not drift.
A query starting with `@` asks for a device instead: only devices match, by title in the same
three tiers and then by a substring of kind or where. Devices never appear without `@`.
Both implementations run against `tests/match_cases.json`.
"""

from collections.abc import Iterable
from urllib.parse import quote_plus

from jikido.items import DeviceEntry, Item

DEVICE = "@"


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


def rank_devices(devices: Iterable[DeviceEntry], query: str) -> list[DeviceEntry]:
    """Active devices matching query (the text after `@`), best first."""
    needle = query.strip().lower()
    if not needle:
        return []
    tiers: list[list[DeviceEntry]] = [[], [], [], []]
    for device in devices:
        if not device.active:
            continue
        title = device.title.lower()
        if title == needle:
            tiers[0].append(device)
        elif title.startswith(needle):
            tiers[1].append(device)
        elif needle in title:
            tiers[2].append(device)
        elif any(needle in (field or "").lower() for field in (device.kind, device.where)):
            tiers[3].append(device)
    return [d for tier in tiers for d in sorted(tier, key=lambda d: (d.title.lower(), d.key))]


def resolve(
    items: Iterable[Item],
    query: str,
    search: str | None,
    devices: Iterable[DeviceEntry] = (),
) -> str | None:
    """Where Enter goes: the top match, else the search URL; `!` goes straight to search.
    A `@` query goes to the top device's url, or nowhere: it never searches."""
    text = query.strip()
    if not text:
        return None
    if text.startswith(DEVICE):
        ranked = rank_devices(devices, text[len(DEVICE) :])
        return ranked[0].url if ranked else None
    if not text.startswith("!"):
        ranked_items = rank(items, text)
        if ranked_items:
            return ranked_items[0].url
    if search is None:
        return None
    return search.replace("{query}", quote_plus(text))
