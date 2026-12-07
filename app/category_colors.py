"""Category colors: pure assignment rules, independent of storage and HTTP.

Colors are presentation only. They never enter the taxonomy fingerprint, the AI
payload, or matching, so changing one cannot invalidate tags.
"""

from __future__ import annotations

import colorsys
import re
from collections.abc import Iterable, Sequence

COLOR_PATTERN = re.compile(r"^#[0-9a-f]{6}$")

# The colors the dashboard chart has always used, kept for the categories that
# had them. Names are matched exactly against the default taxonomy.
LEGACY_NAMED = {
    "Housing": "#5b3df5",
    "Groceries": "#22a06b",
    "Restaurants": "#ff6b4a",
    "Car / fuel": "#f5b32e",
    "Subscriptions / digital": "#e64b9a",
    "Phone / internet": "#3b9eff",
    "Income": "#14b8a6",
    "Reimbursements / refunds": "#3b9eff",
    "Gifts / interest": "#f5b32e",
    "Unknown": "#6b6584",
    "Transfers": "#6b6584",
}
LEGACY_PALETTE = (
    "#5b3df5",
    "#22a06b",
    "#ff6b4a",
    "#f5b32e",
    "#e64b9a",
    "#3b9eff",
    "#14b8a6",
    "#6b6584",
)


class InvalidColor(ValueError):
    """A color was not a lowercase #rrggbb value."""


def normalize_color(value: str) -> str:
    color = value.strip().lower()
    if not COLOR_PATTERN.fullmatch(color):
        raise InvalidColor("Colors must look like #1a2b3c.")
    return color


def legacy_color(name: str) -> str:
    """The color the frontend derived from the name before colors were stored."""
    if name in LEGACY_NAMED:
        return LEGACY_NAMED[name]
    value = 0
    for char in name:
        value = (value * 31 + ord(char)) & 0xFFFFFFFF
    return LEGACY_PALETTE[value % len(LEGACY_PALETTE)]


def _generated(index: int) -> str:
    # Golden-angle hue steps spread successive colors apart; two lightness bands
    # keep them readable on both light and dark surfaces.
    hue = (index * 0.618033988749895) % 1.0
    lightness = 0.55 if index % 2 == 0 else 0.48
    red, green, blue = colorsys.hls_to_rgb(hue, lightness, 0.62)
    return f"#{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"


def next_free_color(used: Iterable[str]) -> str:
    taken = set(used)
    for color in LEGACY_PALETTE:
        if color not in taken:
            return color
    index = 0
    while _generated(index) in taken:
        index += 1
    return _generated(index)


def assign_distinct(names: Sequence[str], taken: Iterable[str] = ()) -> list[str]:
    """Give each name one color, preferring its legacy color when still free.

    Deterministic. Colors the chart named explicitly are placed first, then
    colors that were only derived from a name hash; whichever category cannot
    keep its legacy color receives the next free one.
    """
    used = set(taken)
    result: dict[int, str] = {}
    # Unknown keeps the neutral gray over Transfers, which shares it.
    order = sorted(
        (i for i, n in enumerate(names) if n in LEGACY_NAMED),
        key=lambda i: names[i] != "Unknown",
    )
    order += [i for i, n in enumerate(names) if n not in LEGACY_NAMED]
    reserved = {legacy_color(name) for name in names}
    for index in order:
        color = legacy_color(names[index])
        if color in used:
            # Avoid colors other categories still want to keep.
            color = next_free_color(used | reserved)
        used.add(color)
        result[index] = color
    return [result[i] for i in range(len(names))]
