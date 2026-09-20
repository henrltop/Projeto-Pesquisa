from datetime import datetime

from django import template

register = template.Library()

_FORMATOS_ENTRADA = ("%Y-%m-%d", "%d/%m/%Y")

_MESES_ABNT = {
    1: "jan.", 2: "fev.", 3: "mar.", 4: "abr.", 5: "maio", 6: "jun.",
    7: "jul.", 8: "ago.", 9: "set.", 10: "out.", 11: "nov.", 12: "dez.",
}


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


def mes_abnt(dia: int, mes: int, ano: int) -> str:
    """'DD mes. AAAA' no padrao de data da ABNT (NBR 6023). Reaproveitado tambem para a
    data de acesso das citacoes (apps.documents.forms.citacao_abnt), que parte de um
    date.today() em vez de uma string de data_pub."""
    return f"{dia:02d} {_MESES_ABNT[mes]} {ano}"


@register.filter(name="data_abnt")
def data_abnt(valor):
    """Formata data_pub (mesmos formatos aceitos por data_br) como 'DD mes. AAAA' (ABNT)."""
    if not valor:
        return ""
    for formato in _FORMATOS_ENTRADA:
        try:
            d = datetime.strptime(valor, formato)
            return mes_abnt(d.day, d.month, d.year)
        except ValueError:
            continue
    return valor
