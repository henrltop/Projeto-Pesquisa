import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, CharField, F, OuterRef, Q, Subquery, Value, When
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.openai_client import OpenAIMetadataExtractor
from apps.reviews.forms import panel_context
from apps.reviews.models import Review
from apps.searches.models import SearchJob

from .forms import DocumentMetadataForm, metadata_panel_context
from .models import Classification, Document, DocumentMetadata

logger = logging.getLogger(__name__)


@login_required
@never_cache
def document_list(request):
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

    ano = request.GET.get("ano", "").strip()
    termo = request.GET.get("q", "").strip()
    classe = request.GET.get("classe", "").strip()
    busca = request.GET.get("busca", "").strip()
    tipo = request.GET.get("tipo", "").strip()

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
        # tipo_ato e texto livre da IA; "contem" pega variacoes
        # (ex.: "concurso" casa "Edital de concurso" e "Concurso publico").
        qs = qs.filter(ultimo_tipo__icontains=tipo)

    busca_obj = None
    if busca.isdigit():
        busca_obj = SearchJob.objects.filter(pk=int(busca)).first()
        # documentos que tiveram alguma classificacao vinculada a essa busca
        qs = qs.filter(classificacoes__search_job_id=int(busca)).distinct()

    paginator = Paginator(qs, 25)
    page = paginator.get_page(request.GET.get("page", 1))

    # lista de buscas para o seletor (so as que tem documentos classificados)
    buscas = (
        SearchJob.objects
        .filter(classificacoes__isnull=False)
        .distinct()
        .order_by("-created_at")
        .values("id", "termo", "ano_inicio", "ano_fim")
    )

    # tipos de ato distintos para sugestoes (autocomplete) do filtro por tipo
    tipos = (
        Classification.objects
        .exclude(tipo_ato="")
        .values_list("tipo_ato", flat=True)
        .distinct()
        .order_by("tipo_ato")
    )

    return render(
        request,
        "documents/list.html",
        {
            "page": page,
            "filtros": {"ano": ano, "q": termo, "classe": classe, "busca": busca, "tipo": tipo},
            "classes": Classification.Classificacao.choices,
            "buscas": buscas,
            "busca_obj": busca_obj,
            "tipos": tipos,
        },
    )


def _paginas_contexto(doc, classificacoes) -> list[int]:
    """Reune todas as paginas de contexto registradas nas classificacoes do doc.

    Retorna a lista de paginas VIZINHAS (exclui a propria pagina-alvo), ordenada.
    """
    paginas: set[int] = set()
    for c in classificacoes:
        if not c.paginas_contexto:
            continue
        for parte in c.paginas_contexto.split(","):
            parte = parte.strip()
            if parte.isdigit():
                paginas.add(int(parte))
    paginas.discard(doc.pagina)
    return sorted(paginas)


def _paginas_do_ato(doc, classificacoes) -> list[int]:
    """Paginas que formam o ato (alvo + contexto da classificacao mais recente)."""
    for c in classificacoes:  # ja ordenadas por -created_at
        if c.paginas_contexto:
            ps = [int(x) for x in c.paginas_contexto.split(",") if x.strip().isdigit()]
            if ps:
                return sorted(set(ps) | {doc.pagina})
    return [doc.pagina]


def _texto_completo(doc, classificacoes) -> str:
    """Concatena o texto OCR de TODAS as paginas do ato num texto unico continuo."""
    from apps.core.pdf_text import texto_da_pagina

    paginas = _paginas_do_ato(doc, classificacoes)
    partes: list[str] = []
    for p in paginas:
        if p == doc.pagina:
            txt = doc.texto_bruto or ""
        else:
            txt = texto_da_pagina(doc.tipo_edicao, doc.edicao_id, p) or ""
        txt = txt.strip()
        if not txt:
            continue
        if len(paginas) > 1:
            partes.append(f"────────── página {p} ──────────\n{txt}")
        else:
            partes.append(txt)
    return "\n\n".join(partes)


@login_required
@never_cache
def document_detail(request, pk: int):
    doc = get_object_or_404(Document, pk=pk)
    classificacoes = list(doc.classificacoes.all().order_by("-created_at"))
    paginas_ctx = _paginas_contexto(doc, classificacoes)

    # termo buscado para o "marcar palavra" (da classificacao mais recente que tiver)
    termo_buscado = ""
    for c in classificacoes:
        if c.termo_buscado:
            termo_buscado = c.termo_buscado
            break

    ctx = {
        "classificacoes": classificacoes,
        "paginas_contexto": paginas_ctx,
        "paginas_ato": _paginas_do_ato(doc, classificacoes),
        "texto_completo": _texto_completo(doc, classificacoes),
        "termo_buscado": termo_buscado,
        "ver_respostas_brutas": getattr(
            getattr(request.user, "profile", None), "ver_respostas_brutas", False
        ),
    }
    # painel de validacao inline (doc, form, decisoes, decisao_concordante, ...)
    ctx.update(panel_context(doc, request=request))
    return render(request, "documents/detail.html", ctx)


def _garantir_pdf_pagina(doc: "Document", pagina: int):
    """Garante o PDF de uma pagina no disco (baixa sob demanda). Retorna o Path ou None."""
    import os
    from pathlib import Path

    from django.conf import settings

    from apps.core.iomat_client import baixar_pdf

    if pagina < 1:
        return None
    nome = f"DOE_MT_{doc.ano}_Edicao_{doc.edicao_id}_Pagina_{pagina}.pdf"
    pdf_dir = Path(settings.MEDIA_ROOT) / "pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    destino = pdf_dir / nome
    if not destino.exists():
        try:
            baixar_pdf(doc.tipo_edicao, doc.edicao_id, pagina, str(destino))
        except Exception:  # noqa: BLE001
            return None
    if not destino.exists():
        return None
    # Retencao para auditoria: renova o mtime a cada visualizacao (limpar_pdfs_antigos
    # so remove PDFs nao-corpus que ficaram 2+ dias sem serem abertos).
    try:
        os.utime(destino, None)
    except OSError:
        pass
    return destino


@login_required
def document_contexto_pdf(request, pk: int, pagina: int):
    """Garante o PDF de uma pagina e devolve JSON com a URL (servida pelo Django).

    A URL aponta para uma rota do Django (sob '/'), NAO para /media/: o proxy
    institucional (IFMT) nao encaminha /media/ e devolve 404. Assim o PDF passa
    pelo mesmo caminho que ja funciona para o resto do app.
    """
    doc = get_object_or_404(Document, pk=pk)
    destino = _garantir_pdf_pagina(doc, pagina)
    if destino is None:
        return JsonResponse({"ok": False, "erro": "pagina nao encontrada"}, status=404)
    url = reverse("documents:pagina_pdf", args=[doc.pk, pagina])
    return JsonResponse({"ok": True, "url": url, "pagina": pagina})


@login_required
def document_pagina_pdf(request, pk: int, pagina: int):
    """Serve o PDF de uma pagina como stream pelo Django (exige login).

    Contorna o proxy institucional que nao encaminha /media/.
    """
    doc = get_object_or_404(Document, pk=pk)
    destino = _garantir_pdf_pagina(doc, pagina)
    if destino is None:
        raise Http404("pagina nao encontrada")
    return FileResponse(open(destino, "rb"), content_type="application/pdf")


def _doc_eh_relevante(doc: Document) -> bool:
    review = doc.review_final
    return bool(review and review.eh_relevante)


@login_required
@require_http_methods(["POST"])
def gerar_metadados(request, pk: int):
    """Chama a IA para preencher DocumentMetadata a partir do texto do ato (sob demanda)."""
    doc = get_object_or_404(Document, pk=pk)
    if not _doc_eh_relevante(doc):
        messages.error(request, "Só é possível gerar metadados para documentos relevantes.")
    else:
        profile = request.user.profile
        api_key = profile.get_openai_key()
        modelo = profile.modelo_efetivo
        if not api_key or not modelo:
            messages.error(request, "Configure sua chave e modelo de IA no perfil antes de gerar metadados.")
        else:
            try:
                extractor = OpenAIMetadataExtractor(
                    api_key=api_key, model=modelo, base_url=profile.base_url_efetivo,
                )
                extraido = extractor.extrair(doc.texto_bruto or "")
                DocumentMetadata.objects.update_or_create(
                    document=doc,
                    defaults={
                        "tipo_ato": extraido.tipo_ato,
                        "numero_identificacao": extraido.numero_identificacao,
                        "local_emissao": extraido.local_emissao,
                        "data_emissao": extraido.data_emissao,
                        "esfera_legislativa": extraido.esfera_legislativa,
                        "esfera_abrangencia": extraido.esfera_abrangencia,
                        "ente_emissor": extraido.ente_emissor,
                        "ente_emissor_assinante": extraido.ente_emissor_assinante,
                        "ementa": extraido.ementa,
                        "resumo_verbete": extraido.resumo_verbete,
                        "elementos_tematicos": extraido.elementos_tematicos,
                        "gerado_por_ia": True,
                        "modelo_ia": modelo,
                        "resposta_crua": extraido.resposta_crua,
                        "editado_manualmente": False,
                        "tokens_input": extraido.tokens_input,
                        "tokens_output": extraido.tokens_output,
                    },
                )
            except Exception:  # noqa: BLE001
                logger.exception("Falha ao gerar metadados do doc %s", doc.pk)
                messages.error(request, "Falha ao gerar metadados com IA. Tente novamente.")

    if request.htmx:
        return render(request, "_partials/_metadata_panel.html", metadata_panel_context(doc, request=request))
    return redirect(doc.get_absolute_url())


@login_required
@require_http_methods(["POST"])
def salvar_metadados(request, pk: int):
    doc = get_object_or_404(Document, pk=pk)
    if not _doc_eh_relevante(doc):
        messages.error(request, "Só é possível editar metadados de documentos relevantes.")
        if request.htmx:
            return render(request, "_partials/_metadata_panel.html", metadata_panel_context(doc, request=request))
        return redirect(doc.get_absolute_url())

    instance = getattr(doc, "metadata", None)
    form = DocumentMetadataForm(request.POST, instance=instance)
    if form.is_valid():
        metadata = form.save(commit=False)
        metadata.document = doc
        metadata.editado_manualmente = True
        metadata.save()
        if request.htmx:
            return render(request, "_partials/_metadata_panel.html", metadata_panel_context(doc, request=request))
        messages.success(request, "Metadados salvos.")
        return redirect(doc.get_absolute_url())

    if request.htmx:
        return render(
            request, "_partials/_metadata_panel.html",
            metadata_panel_context(doc, form=form, request=request),
        )
    return redirect(doc.get_absolute_url())
