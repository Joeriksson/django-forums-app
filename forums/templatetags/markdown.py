from django import template

from forums.markdown import render

register = template.Library()


@register.filter()
def render_markdown(value):
    return render(value)


@register.filter()
def render_markdown_without_images(value):
    """For direct messages and the reports of them (forums/markdown.py)."""
    return render(value, images=False)
