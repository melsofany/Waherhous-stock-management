"""`{{ user|person }}` — the name a person is read by, in one place."""

from django import template

from ..people import person_initial, person_label, person_name

register = template.Library()


@register.filter
def person(user):
    return person_name(user)


@register.filter
def account(user):
    return person_label(user)


@register.filter
def initial(user):
    return person_initial(user)
