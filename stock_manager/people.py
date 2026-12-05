"""The person behind an account.

The operator's rule: a screen that names somebody shows the person's own name —
«Ahmed Youssef» — and the user name (`LIFEENDY`) is the key he signs in with, not
a name to read in a table. When nobody wrote a name the user name is still the
honest answer, so nothing reads as blank.
"""


def person_name(user):
    """«Ahmed Youssef», or the user name when the account has no name.

    A row from ``site_accounts()`` is a dict, not a user: it carries the name it
    was built with, so a template can pass either to the same filter.
    """
    if user is None:
        return "—"
    if isinstance(user, dict):
        return str(user.get("name") or user.get("username") or "—")
    full = (getattr(user, "get_full_name", None) and user.get_full_name() or "").strip()
    if full:
        return full
    return str(getattr(user, "get_username", lambda: "")() or "") or "—"


def person_label(user):
    """«Ahmed Youssef (LIFEENDY)» where the account itself is the subject.

    The users page and the phone roster are about accounts, so the login name has
    to stay visible there; every other table names a person.
    """
    if user is None:
        return "—"
    name = person_name(user)
    if isinstance(user, dict):
        username = str(user.get("username") or "")
    else:
        username = str(getattr(user, "get_username", lambda: "")() or "")
    if not username or name == username:
        return name
    return f"{name} ({username})"


def person_initial(user):
    """The avatar letter: the person's, not the login's."""
    name = person_name(user)
    return name[:1].upper() if name and name != "—" else "?"
