from django import template

from requests_offers.models import Mission

register = template.Library()


@register.filter
def status_label(value):
    return dict(Mission.Status.choices).get(value, value)
