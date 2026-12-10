"""Filtro da lista de documentos, compartilhado entre a tela de lista e a navegacao
sequencial da revisao (apps.reviews.views.review_document) — mesma fonte de verdade,
para que "proximo/anterior" seja sempre exatamente a mesma lista que a pesquisadora via."""
from __future__ import annotations

from django.db.models import Case, CharField, F, OuterRef, Q, QuerySet, Subquery, Value, When

from apps.reviews.models import Review

from .models import Classification, Document


def documentos_filtrados_qs(filtros: dict) -> QuerySet[Document]:
    """filtros: {"ano", "q", "classe", "busca", "tipo", "origem"} (strings, como vem de request.GET)."""
    ultima_classe = (
        Classification.objects
        .filter(document=OuterRef("pk"))
        .order_by("-created_at")
        .values("classificacao")[:1]
    )
    ultima_review = (
        Review.objects
        .filter(document=OuterRef("pk"))
        .order_by("-created_at")
        .values("decisao")[:1]
    )
    ultimo_tipo = (
        Classification.objects
        .filter(document=OuterRef("pk"))
        .order_by("-created_at")
        .values("tipo_ato")[:1]
    )
    qs = Document.objects.all().annotate(
        ultima_classe=Subquery(ultima_classe),
        ultima_review=Subquery(ultima_review),
        ultimo_tipo=Subquery(ultimo_tipo),
    ).annotate(
        estado_efetivo=Case(
            When(ultima_review="super_relevante", then=Value("super_relevante")),
            When(ultima_review="aprovado", then=Value("relevante")),
            When(ultima_review="ressalva", then=Value("relevante")),
            When(ultima_review="rejeitado", then=Value("irrelevante")),
            default=F("ultima_classe"),
            output_field=CharField(),
        ),
    )

    ano = (filtros.get("ano") or "").strip()
    termo = (filtros.get("q") or "").strip()
    classe = (filtros.get("classe") or "").strip()
    busca = (filtros.get("busca") or "").strip()
    tipo = (filtros.get("tipo") or "").strip()
    origem = (filtros.get("origem") or "").strip()

    if ano.isdigit():
        qs = qs.filter(ano=int(ano))
    if termo:
        qs = qs.filter(
            Q(texto_bruto__icontains=termo)
            | Q(classificacoes__termo_buscado__icontains=termo)
        ).distinct()
    if classe in dict(Classification.Classificacao.choices):
        qs = qs.filter(estado_efetivo=classe)
    if tipo:
        qs = qs.filter(ultimo_tipo__icontains=tipo)
    if busca.isdigit():
        qs = qs.filter(classificacoes__search_job_id=int(busca)).distinct()
    if origem == "ia":
        qs = qs.filter(ultima_review__isnull=True, ultima_classe__isnull=False)
    elif origem == "hum":
        qs = qs.filter(ultima_review__isnull=False)

    return qs


def vizinhos_na_lista(doc_id: int, filtros: dict) -> tuple[int | None, int | None]:
    """(anterior_id, proximo_id) do documento dentro da lista filtrada, na mesma ordem
    da tabela (-primeiro_visto_em, com pk como desempate para ordem estavel)."""
    pks = list(
        documentos_filtrados_qs(filtros)
        .order_by("-primeiro_visto_em", "pk")
        .values_list("pk", flat=True)
    )
    try:
        idx = pks.index(doc_id)
    except ValueError:
        return None, None
    anterior = pks[idx - 1] if idx > 0 else None
    proximo = pks[idx + 1] if idx < len(pks) - 1 else None
    return anterior, proximo


def documentos_aprovados_da_busca(busca_id: int) -> QuerySet[Document]:
    """Documentos de uma busca aprovados na revisao humana — ver documentos_aprovados_das_buscas."""
    return documentos_aprovados_das_buscas([busca_id])


def documentos_aprovados_das_buscas(busca_ids) -> QuerySet[Document]:
    """Documentos de uma ou mais buscas aprovados na revisao humana (Review.RELEVANTES).

    Usado pela exportacao (documents/exportar.html). Documento presente em mais de uma
    busca sai uma vez so (distinct). A ordem e cronologica (ano/edicao/pagina), misturando
    as buscas, nao a da lista na tela (-primeiro_visto_em): numa planilha de pesquisa o
    util e seguir a ordem de publicacao.
    """
    return (
        Document.objects
        .filter(
            classificacoes__search_job_id__in=list(busca_ids),
            reviews__decisao__in=Review.RELEVANTES,
        )
        .distinct()
        .select_related("metadata")
        .order_by("ano", "edicao_id", "pagina")
    )


def documentos_publicos_qs() -> QuerySet[Document]:
    """Documentos com pagina publica: ULTIMA revisao humana favoravel (Review.RELEVANTES) e
    metadados ja gerados -- o mesmo criterio de apps.documents.views._documento_eh_publico
    (que usa doc.review_final), em forma de consulta. Usado pela linha do tempo da home
    publica: um ato aprovado e depois rejeitado nao pode aparecer com link para um 404."""
    ultima_decisao = (
        Review.objects
        .filter(document=OuterRef("pk"))
        .order_by("-created_at")
        .values("decisao")[:1]
    )
    return (
        Document.objects
        .annotate(decisao_final=Subquery(ultima_decisao))
        .filter(decisao_final__in=Review.RELEVANTES, metadata__isnull=False)
        .select_related("metadata")
    )
