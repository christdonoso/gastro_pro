import json

from django import template
from django.utils.safestring import mark_safe

from apps.core.http import Encoder

register = template.Library()


@register.simple_tag
def json_data(value):
    """json_script con el codificador de la app; escapa <, > y & para que no pueda cerrar la etiqueta."""
    text = json.dumps(value, cls=Encoder, ensure_ascii=False)
    for char, code in (('<', '\\u003C'), ('>', '\\u003E'), ('&', '\\u0026')):
        text = text.replace(char, code)
    return mark_safe(f'<script id="data" type="application/json">{text}</script>')
