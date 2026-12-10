"""Finding an item by what a person knows about it.

The operator: «عند البحث بالوصف يجب أن يشمل التوصيف العربي». A description is
typed in whichever language the article is written in — «شيكارة أسمنت» is the
same item as "Cement bag 50kg" — so a search that only reads `description`
finds half the catalogue and looks like missing stock.

Every screen that searches an item asks this one function, so the next page
cannot forget the Arabic name.
"""

from django.db.models import Q


def item_search_q(query, prefix=""):
    """A Q matching an item by code, English name, Arabic name or internal code.

    `prefix` is the relation path when the item is reached through another
    model (`item__` for a shop row or a site request).
    """
    query = (query or "").strip()
    if not query:
        return Q()

    def term(name):
        return Q(**{f"{prefix}{name}__icontains": query})

    return (
        term("sku")
        | term("description")
        | term("arabic_name")
        | term("internal_group__code")
    )
