"""Template filters used by the shared list and detail templates."""

from django import template

register = template.Library()


@register.filter
def attr(obj, name):
    return getattr(obj, name, '')


@register.filter
def label(column):
    """Column name -> readable header: 'maintenance_type' -> 'Maintenance Type'."""
    name = str(column)
    acronyms = {'id': 'ID', 'sku': 'SKU'}
    return acronyms.get(name, name.replace('_', ' ').title())
