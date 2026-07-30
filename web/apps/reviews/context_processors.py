"""Context processors do app de revisão."""
from .queries import fila_pendentes_qs


def fila_badge(request):
    """Expõe a contagem de duvidosos pendentes para o badge da sidebar.

    Mesma query da fila de revisão (fonte única), portanto o badge nunca
    diverge do que a fila mostra.
    """
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    return {"fila_pendentes_count": fila_pendentes_qs().count()}
