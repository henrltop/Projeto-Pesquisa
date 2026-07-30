"""Queries compartilhadas da fila de revisao.

Fonte unica da verdade para "duvidosos aguardando revisao": painel,
fila de revisao e detalhe da busca devem todos contar a partir daqui.
"""
from django.db.models import Exists, OuterRef, QuerySet, Subquery

from apps.documents.models import Classification, Document
from apps.reviews.models import Review


def fila_pendentes_qs() -> QuerySet[Document]:
    """Documentos cuja classificacao mais recente e 'duvidoso' e que ainda nao tem review."""
    ultima_classe = (
        Classification.objects
        .filter(document=OuterRef("pk"))
        .order_by("-created_at")
        .values("classificacao")[:1]
    )
    tem_review = Review.objects.filter(document=OuterRef("pk"))
    return (
        Document.objects
        .annotate(ultima_classe=Subquery(ultima_classe), tem_review=Exists(tem_review))
        .filter(ultima_classe=Classification.Classificacao.DUVIDOSO, tem_review=False)
        .order_by("ano", "pagina")
    )


def fila_pendentes_da_busca_qs(search_job_id: int) -> QuerySet[Document]:
    """Recorte da fila global: so os documentos classificados por uma busca especifica."""
    return (
        fila_pendentes_qs()
        .filter(classificacoes__search_job_id=search_job_id)
        .distinct()
    )
