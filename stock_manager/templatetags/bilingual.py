from django import template
from django.utils.html import format_html, format_html_join

from stock_manager.bilingual import display_name

register = template.Library()


@register.filter
def with_arabic(english, arabic=""):
    """English name, with the Arabic name on its own right-to-left line below.

    Use wherever a table or card shows an item description. Escaping is
    handled by format_html, so the names are safe to pass in.
    """
    english = (english or "").strip()
    arabic = (arabic or "").strip()
    if not arabic:
        return english
    if not english:
        return format_html('<span dir="rtl" class="sap-arabic">{}</span>', arabic)
    return format_html(
        '{}<br><span dir="rtl" class="sap-arabic">{}</span>', english, arabic
    )


@register.filter
def plain_name(english, arabic=""):
    return display_name(english, arabic)
