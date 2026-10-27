import csv
import logging
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.links import descricao_curta, url_absoluta
from apps.core.openai_client import OpenAIMetadataExtractor
from apps.reviews.forms import panel_context
from apps.searches.models import SearchJob

from .forms import (
    COLUNAS_EXPORTACAO,
    DocumentMetadataForm,
    _citacao_abnt,
    dados_exportacao,
    metadata_panel_context,
)
from .fichas import gerar_fichas_docx
from .models import Classification, Document, DocumentMetadata
from .qr import qr_svg
from .queries import documentos_aprovados_da_busca, documentos_filtrados_qs

logger = logging.getLogger(__name__)


@login_required
@never_cache
def document_list(request):
    ano = request.GET.get("ano", "").strip()
    termo = request.GET.get("q", "").strip()
    classe = request.GET.get("classe", "").strip()
    busca = request.GET.get("busca", "").strip()
    tipo = request.GET.get("tipo", "").strip()
    origem = request.GET.get("origem", "").strip()
    filtros = {"ano": ano, "q": termo, "classe": classe, "busca": busca, "tipo": tipo, "origem": origem}

    qs = documentos_filtrados_qs(filtros)

    busca_obj = None
    if busca.isdigit():
        busca_obj = SearchJob.objects.filter(pk=int(busca)).first()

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
            "filtros": filtros,
            # Carregada pro link "validar" -> tela de revisao poder navegar
            # sequencialmente pela mesma lista filtrada (ver apps.reviews.views.review_document).
            "querystring_atual": urlencode({k: v for k, v in filtros.items() if v}),
            "classes": Classification.Classificacao.choices,
            "origens": (("ia", "IA"), ("hum", "HUM")),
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


def _documento_eh_publico(doc: "Document") -> bool:
    """Criterio da pagina publica de um documento: aprovado/ressalva/super relevante na
    revisao humana E ja com DocumentMetadata gerada (sem isso a pagina ficaria sem
    descricao nem citacao — ver apps.core.tasks.gerar_metadados_documento, que garante
    essa metadata no momento da aprovacao)."""
    review = doc.review_final
    return bool(review and review.eh_relevante and getattr(doc, "metadata", None) is not None)


def document_detail(request, pk: int):
    """Mesma URL serve dois publicos: pesquisador logado ve a pagina de manutencao de
    sempre; visitante anonimo ve a versao publica, so quando o documento for elegivel
    (ver _documento_eh_publico) — senao 404, sem revelar se o documento existe ou nao.
    """
    doc = get_object_or_404(Document, pk=pk)
    if request.user.is_authenticated:
        return _document_detail_interno(request, doc)
    return _document_detail_publico(request, doc)


@never_cache
def _document_detail_interno(request, doc: "Document"):
    """Pagina de manutencao (revisao/pesquisa) — comportamento intocado, so extraido de
    document_detail para virar um dos dois ramos do despachante acima."""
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


@never_cache
def _document_detail_publico(request, doc: "Document"):
    """Ficha publica de um documento: PDF sem marcacao de termo, botao Ver no IOMAT,
    citacao ABNT e uma whitelist minima de campos — nada de dados de revisao/custo/IA
    interna. 404 se o documento nao for publico (ver _documento_eh_publico)."""
    if not _documento_eh_publico(doc):
        raise Http404("Documento não disponível publicamente.")
    classificacoes = list(doc.classificacoes.all().order_by("-created_at"))
    metadata = doc.metadata
    url_publica = doc.url_publica(request)
    ctx = {
        "doc": doc,
        "paginas_ato": _paginas_do_ato(doc, classificacoes),
        "tipo_ato": metadata.tipo_ato,
        "resumo": metadata.resumo_verbete,
        "citacao_abnt": _citacao_abnt(doc, metadata, request=request),
        "url_publica": url_publica,
        # SVG gerado pelo segno a partir da propria URL do documento — sem entrada do usuario.
        "qr_svg": mark_safe(qr_svg(url_publica)),  # noqa: S308
        # Cartao de previa ao compartilhar o link — so campos que a pagina ja mostra.
        "og": {
            "type": "article",
            "title": metadata.numero_identificacao.strip() or metadata.tipo_ato.strip() or doc.nome_edicao,
            "description": descricao_curta(metadata.resumo_verbete),
            "url": url_publica,
            "image": url_absoluta(static("img/logo-ifmt.png"), request),
        },
    }
    return render(request, "documents/detail_publico.html", ctx)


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


def _pagina_liberada_para_anonimo(doc: "Document", pagina: int) -> bool:
    """Visitante anonimo so acessa paginas do proprio ato de um documento publico — nunca
    qualquer pagina da edicao (evita abrir paginas vizinhas fora do que foi revisado)."""
    if not _documento_eh_publico(doc):
        return False
    classificacoes = list(doc.classificacoes.all().order_by("-created_at"))
    return pagina in _paginas_do_ato(doc, classificacoes)


def document_contexto_pdf(request, pk: int, pagina: int):
    """Garante o PDF de uma pagina e devolve JSON com a URL (servida pelo Django).

    A URL aponta para uma rota do Django (sob '/'), NAO para /media/: o proxy
    institucional (IFMT) nao encaminha /media/ e devolve 404. Assim o PDF passa
    pelo mesmo caminho que ja funciona para o resto do app.

    Logado: acesso total, como sempre (necessario para auditoria de qualquer documento).
    Anonimo: so quando o documento e publico e a pagina pertence ao proprio ato (ver
    _pagina_liberada_para_anonimo) — e o que sustenta a ficha publica de um documento.
    """
    doc = get_object_or_404(Document, pk=pk)
    if not request.user.is_authenticated and not _pagina_liberada_para_anonimo(doc, pagina):
        return JsonResponse({"ok": False, "erro": "nao autorizado"}, status=404)
    destino = _garantir_pdf_pagina(doc, pagina)
    if destino is None:
        return JsonResponse({"ok": False, "erro": "pagina nao encontrada"}, status=404)
    url = reverse("documents:pagina_pdf", args=[doc.pk, pagina])
    return JsonResponse({"ok": True, "url": url, "pagina": pagina})


def document_pagina_pdf(request, pk: int, pagina: int):
    """Serve o PDF de uma pagina como stream pelo Django.

    Contorna o proxy institucional que nao encaminha /media/. Mesma regra de acesso de
    document_contexto_pdf (ver ali) — anonimo so nas paginas do proprio ato publico.
    """
    doc = get_object_or_404(Document, pk=pk)
    if not request.user.is_authenticated and not _pagina_liberada_para_anonimo(doc, pagina):
        raise Http404("pagina nao encontrada")
    destino = _garantir_pdf_pagina(doc, pagina)
    if destino is None:
        raise Http404("pagina nao encontrada")
    return FileResponse(open(destino, "rb"), content_type="application/pdf")


def _doc_eh_relevante(doc: Document) -> bool:
    review = doc.review_final
    return bool(review and review.eh_relevante)


def _extrair_e_gravar_metadados(doc: Document, profile) -> None:
    """Chama a IA e grava DocumentMetadata do documento. Propaga excecao em caso de falha.

    Compartilhado entre a geracao de um documento (gerar_metadados) e a geracao em lote
    da exportacao por busca (exportar_gerar), para que as duas gravem exatamente os
    mesmos campos.
    """
    modelo = profile.modelo_efetivo
    extractor = OpenAIMetadataExtractor(
        api_key=profile.get_openai_key(), model=modelo, base_url=profile.base_url_efetivo,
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


@login_required
def metadata_panel(request, pk: int):
    """Re-renderiza so o painel de metadados (GET), para o polling HTMX enquanto a task de
    background gera os dados apos uma aprovacao (ver apps.reviews.views.review_document e
    apps.documents.forms.metadata_panel_context, que decide quando parar de pollar).
    """
    doc = get_object_or_404(Document, pk=pk)
    return render(request, "_partials/_metadata_panel.html", metadata_panel_context(doc, request=request))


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
                _extrair_e_gravar_metadados(doc, profile)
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


# ---------------------------------------------------------------------------
# Exportacao da planilha de uma busca (documentos aprovados na revisao humana)
# ---------------------------------------------------------------------------

_SESSAO_FALHAS = "export_metadados_falhas"


def _busca_da_query(request) -> SearchJob:
    """A exportacao so existe no contexto de UMA busca — sem ?busca=N nao ha o que exportar."""
    busca_id = (request.GET.get("busca") or "").strip()
    if not busca_id.isdigit():
        raise Http404("A exportacao exige o filtro de uma busca especifica.")
    return get_object_or_404(SearchJob, pk=int(busca_id))


def _ids_com_falha(request, busca_id: int) -> set[int]:
    """Documentos que ja falharam nesta sessao.

    Sem isso o loop do HTMX escolheria eternamente o mesmo documento pendente: ele falha,
    continua sem metadata, volta a ser "o proximo" — e a tela gira pra sempre gastando IA.
    """
    return set(request.session.get(_SESSAO_FALHAS, {}).get(str(busca_id), []))


def _marcar_falha(request, busca_id: int, doc_id: int) -> None:
    todas = request.session.get(_SESSAO_FALHAS, {})
    ids = set(todas.get(str(busca_id), []))
    ids.add(doc_id)
    todas[str(busca_id)] = sorted(ids)
    request.session[_SESSAO_FALHAS] = todas
    request.session.modified = True


def _estado_exportacao(request, busca: SearchJob) -> dict:
    """Contexto do painel de progresso: quantos aprovados, quantos ja tem metadados, qual o proximo."""
    docs = list(documentos_aprovados_da_busca(busca.pk))
    falhas = _ids_com_falha(request, busca.pk)
    sem_metadata = [d for d in docs if getattr(d, "metadata", None) is None]
    pendentes = [d for d in sem_metadata if d.pk not in falhas]
    com_falha = [d for d in sem_metadata if d.pk in falhas]
    prontos = len(docs) - len(sem_metadata)
    # So conta as fichas quando a fila terminou (e quando o botao aparece): evita uma
    # consulta de review_final por documento a cada passo do loop HTMX de geracao.
    fichas = sum(1 for d in docs if _documento_eh_publico(d)) if not pendentes else 0
    return {
        "busca": busca,
        "total": len(docs),
        "prontos": prontos,
        "restantes": len(pendentes),
        "falhas": len(com_falha),
        "proximo": pendentes[0] if pendentes else None,
        "pct": round(prontos * 100 / len(docs)) if docs else 0,
        "colunas": len(COLUNAS_EXPORTACAO),
        "fichas": fichas,
        "sem_ficha": len(docs) - fichas,
    }


@login_required
@never_cache
def exportar_busca(request):
    """Tela que gera os metadados faltantes dos aprovados e entrega o CSV da planilha."""
    busca = _busca_da_query(request)
    return render(request, "documents/exportar.html", _estado_exportacao(request, busca))


@login_required
@require_http_methods(["POST"])
def exportar_gerar(request):
    """Gera os metadados de UM documento pendente e devolve o painel de progresso.

    O partial se redispara sozinho (hx-trigger="load") enquanto sobrar pendente, entao cada
    requisicao carrega uma unica chamada de IA. Gerar os N documentos numa tacada so estouraria
    o timeout do Gunicorn em producao (58 documentos na maior busca).
    """
    busca = _busca_da_query(request)
    estado = _estado_exportacao(request, busca)
    doc = estado["proximo"]
    if doc is None:
        return render(request, "_partials/_export_progress.html", estado)

    profile = request.user.profile
    try:
        tem_chave = bool(profile.get_openai_key())
    except Exception:  # noqa: BLE001 — FIELD_ENCRYPTION_KEY ausente/invalida derruba o decrypt
        logger.exception("Nao foi possivel ler a chave de IA do usuario %s", request.user.pk)
        tem_chave = False
    if not tem_chave or not profile.modelo_efetivo:
        estado["erro"] = "Configure sua chave e modelo de IA no perfil antes de gerar."
        estado["proximo"] = None  # interrompe o loop; adiantar nada sem chave configurada
        return render(request, "_partials/_export_progress.html", estado)

    try:
        _extrair_e_gravar_metadados(doc, profile)
    except Exception:  # noqa: BLE001
        logger.exception("Falha ao gerar metadados do doc %s (exportacao da busca %s)", doc.pk, busca.pk)
        _marcar_falha(request, busca.pk, doc.pk)

    return render(request, "_partials/_export_progress.html", _estado_exportacao(request, busca))


@login_required
def exportar_csv(request):
    """CSV com as 14 colunas dos aprovados da busca, um documento por linha.

    Delimitador ';' e BOM UTF-8 porque e o que o Excel em pt-BR abre com as colunas ja
    separadas (com ',' ele joga a linha inteira numa celula so). Quebras de linha viram
    espaco, como no botao "Copiar Informacoes" de um documento.
    """
    busca = _busca_da_query(request)

    resposta = HttpResponse(content_type="text/csv; charset=utf-8")
    resposta["Content-Disposition"] = f'attachment; filename="busca-{busca.pk}-aprovados.csv"'
    resposta.write("\ufeff")

    writer = csv.writer(resposta, delimiter=";", quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(COLUNAS_EXPORTACAO)
    for doc in documentos_aprovados_da_busca(busca.pk):
        linha = dados_exportacao(doc, request=request)
        if linha is None:  # defensivo: a query ja filtra por review aprovada
            continue
        writer.writerow([" ".join(str(v or "").split()) for v in linha])
    return resposta


def _nome_arquivo_fichas(busca: SearchJob) -> str:
    """'busca-4-formacao_profissional-fichas.docx': termo sem acentos, '_' no lugar de espaco."""
    nome = slugify(busca.termo).replace("-", "_")[:60].strip("_")
    return f"busca-{busca.pk}-{nome}-fichas.docx" if nome else f"busca-{busca.pk}-fichas.docx"


@login_required
def exportar_fichas(request):
    """DOCX com uma ficha por pagina para a diagramacao do livro (ver apps.documents.fichas).

    So entram os aprovados que ja tem pagina publica (_documento_eh_publico): o livro cita
    a URL de cada ficha, que nao pode dar 404 para o leitor.
    """
    busca = _busca_da_query(request)
    docs = [d for d in documentos_aprovados_da_busca(busca.pk) if _documento_eh_publico(d)]
    titulo = (
        f'Fichas dos documentos — Busca #{busca.pk}: "{busca.termo}" '
        f"({busca.ano_inicio}–{busca.ano_fim})"
    )
    resposta = HttpResponse(
        gerar_fichas_docx(docs, titulo=titulo, request=request),
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    resposta["Content-Disposition"] = f'attachment; filename="{_nome_arquivo_fichas(busca)}"'
    return resposta
