from datetime import datetime

from django import template

register = template.Library()

_FORMATOS_ENTRADA = ("%Y-%m-%d", "%d/%m/%Y")


@register.filter(name="data_br")
def data_br(valor):
    """Formata data_pub (string, formato variavel conforme a fonte) como DD/MM/AAAA."""
    if not valor:
        return ""
    for formato in _FORMATOS_ENTRADA:
        try:
            return datetime.strptime(valor, formato).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return valor
