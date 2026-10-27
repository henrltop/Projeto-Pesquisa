"""Links e textos que saem do site (citacao, QR Code, fichas, meta tags de compartilhamento)."""
from django.conf import settings


def descricao_curta(texto: str, limite: int = 200) -> str:
    """Descricao de meta tag: espacos normalizados e corte em palavra inteira com '…'.

    Nao usa o filtro truncatechars: no Django 5.1.15 ele (e o Truncator) devolve o texto
    cortado com um espaco a mais no comeco.
    """
    texto = " ".join((texto or "").split())
    if len(texto) <= limite:
        return texto
    corte = texto[: limite - 1].rsplit(" ", 1)[0].rstrip(" ,.;:")
    return f"{corte}…"


def url_absoluta(caminho: str, request=None) -> str:
    """Prioriza settings.SITE_URL, para o link sair com o dominio publico mesmo fora de
    uma requisicao (exportacao em lote, task). Sem ele, usa o host da requisicao; sem
    nenhum dos dois, devolve o proprio caminho (relativo).
    """
    if settings.SITE_URL:
        return f"{settings.SITE_URL}{caminho}"
    if request is not None:
        return request.build_absolute_uri(caminho)
    return caminho
