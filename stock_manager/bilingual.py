"""One way to show an item's name in both languages.

The English name (``description``) is always required; the Arabic name is
optional on items created before it became required. Every screen, card,
export and API response goes through ``display_name`` so the two names never
drift apart in presentation.
"""


def display_name(english: str, arabic: str = "") -> str:
    """Plain-text form: "English — عربي", or just the English when no Arabic."""
    english = (english or "").strip()
    arabic = (arabic or "").strip()
    if english and arabic:
        return f"{english} — {arabic}"
    return english or arabic
