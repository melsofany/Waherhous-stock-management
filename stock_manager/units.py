"""Unit conversion for one item: stock unit, the units it is written in, and Oracle's unit.

The warehouse keeps every quantity of an item in its stock unit (``Item.unit``),
as a whole number. A document may be written in any unit the item defines
(``ItemUnit``); it is converted to the stock unit when it moves the stock. The
Oracle sheet is written in ``Item.oracle_unit``, converted from the stock unit.

Two rules keep the numbers honest:

* A unit the item does not define is refused, never guessed. The same name
  ("بالتة") can mean different things for different articles.
* An item with no stock unit yet (created by an older addition) takes any unit
  as the stock unit, as before this module existed.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from django.utils.translation import gettext as _

from .models import ItemUnit

ORACLE_PLACES = Decimal("0.001")


class UnitError(ValueError):
    """A unit the operator must define before the figure can be used."""


def _clean(value) -> str:
    return (value or "").strip()


def to_stock(item, quantity: int, unit) -> int:
    """The whole number of stock units that ``quantity`` of ``unit`` holds."""
    unit = _clean(unit)
    stock_unit = _clean(item.unit)
    if not unit or not stock_unit or unit == stock_unit:
        return quantity
    conversion = ItemUnit.objects.filter(item=item, name=unit).first()
    if conversion is None:
        raise UnitError(
            _("Unit %(unit)s is not defined for %(sku)s. Add it to the item's units first.")
            % {"unit": unit, "sku": item.sku}
        )
    return quantity * conversion.base_per_unit


def to_oracle(item, stock_quantity: int) -> Decimal:
    """The figure Oracle books for ``stock_quantity`` stock units."""
    oracle_unit = _clean(item.oracle_unit)
    stock_unit = _clean(item.unit)
    if not oracle_unit or not stock_unit or oracle_unit == stock_unit:
        return Decimal(stock_quantity)
    conversion = ItemUnit.objects.filter(item=item, name=oracle_unit).first()
    if conversion is None:
        raise UnitError(
            _("Oracle unit %(unit)s is not defined for %(sku)s. Add it to the item's units first.")
            % {"unit": oracle_unit, "sku": item.sku}
        )
    value = Decimal(stock_quantity) / Decimal(conversion.base_per_unit)
    return value.quantize(ORACLE_PLACES, rounding=ROUND_HALF_UP)


def oracle_unit_of(item) -> str:
    """The unit the sheet prints for Oracle: its own, or the stock unit."""
    return _clean(item.oracle_unit) or _clean(item.unit)
