from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.core.dispatcher import dispatch_gerar_metadados
from apps.documents.forms import metadata_panel_context
from apps.documents.models import Classification, Document
from apps.documents.queries import vizinhos_na_lista
from apps.documents.views import _paginas_do_ato

from .forms import ReviewForm
from .models import Review
from .queries import fila_pendentes_qs

_FILTROS_LISTA = ("ano", "q", "classe", "busca", "tipo", "origem")


@login_required
@never_cache
def review_queue(request):
    qs = fila_pendentes_qs().prefetch_related("classificacoes")
    total = qs.count()
    return render(request, "reviews/queue.html", {"fila": qs[:50], "total": total})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def review_document(request, document_id: int):
    doc = get_object_or_404(Document, pk=document_id)
    instance = Review.objects.filter(document=doc).first()

    classificacoes = list(doc.classificacoes.all().order_by("-created_at"))
    classificacao_atual = classificacoes[0] if classificacoes else None
    ia_class = classificacao_atual.classificacao if classificacao_atual else None
    eh_duvidoso = ia_class == Classification.Classificacao.DUVIDOSO

    # Filtros da lista de documentos (busca/ano/classe/tipo), se o pesquisador chegou aqui
    # pelo link "validar" de uma lista filtrada — ver templates/documents/list.html.
    # Presentes tanto no GET quanto no POST porque o <form> reenvia pra essa mesma querystring.
    filtros = {k: request.GET.get(k, "").strip() for k in _FILTROS_LISTA}
    tem_filtro = any(filtros.values())
    querystring = urlencode({k: v for k, v in filtros.items() if v})
    anterior_id, proximo_id = vizinhos_na_lista(doc.pk, filtros) if tem_filtro else (None, None)

    def _url_com_filtro(nome_rota, **kwargs):
        url = reverse(nome_rota, kwargs=kwargs)
        return f"{url}?{querystring}" if querystring else url

    lista_url = f"/documentos/?{querystring}" if querystring else "/documentos/"

    if request.method == "POST":
        form = ReviewForm(request.POST, instance=instance, classificacao_ia=ia_class)
        if form.is_valid():
            review = form.save(commit=False)
            review.document = doc
            review.revisor = request.user
            review.save()
            messages.success(request, f"Documento marcado como {review.get_decisao_display().lower()}.")
            # Documento entrou no corpus da pesquisa agora: dispara a geracao de metadados em
            # background (nao trava o redirect com uma chamada de IA). Idempotente do lado da
            # task — nao reprocessa se o documento ja tiver DocumentMetadata.
            if review.eh_relevante and getattr(doc, "metadata", None) is None:
                dispatch_gerar_metadados(doc.pk, request.user.pk)
            # Documento relevante: fica na mesma pagina em vez de avancar sozinho, pra dar
            # tempo de gerar/copiar os dados da planilha (painel de metadados) antes de seguir.
            if review.eh_relevante:
                return redirect(_url_com_filtro("reviews:review", document_id=doc.pk))
            # Prioridade 1: veio de uma lista filtrada -> navega em sequencia por ELA (passa
            # por todos os documentos, ja validados ou nao), voltando pra lista no final.
            if tem_filtro:
                if proximo_id:
                    return redirect(_url_com_filtro("reviews:review", document_id=proximo_id))
                messages.info(request, "Você chegou ao fim da lista.")
                return redirect(lista_url)
            # Prioridade 2 (comportamento existente, sem filtro): duvidoso segue o fluxo de
            # fila global (avanca para o proximo pendente). "Validar" de um nao-duvidoso volta
            # para o proprio documento.
            if eh_duvidoso:
                proximo = fila_pendentes_qs().exclude(pk=doc.pk).first()
                if proximo:
                    return redirect("reviews:review", document_id=proximo.pk)
                messages.info(request, "Fila de revisão zerada. Bom trabalho!")
                return redirect("reviews:queue")
            return redirect(doc.get_absolute_url())
    else:
        # A justificativa anterior ja aparece no card de historico (com "ver mais"); o campo
        # comeca em branco pra nao dar a impressao de que reenviar sem mexer repete o texto
        # antigo. So o campo do form muda — o "instance"/"existente" usado no historico
        # continua intacto (nao mutamos o objeto do banco).
        initial = {"comentario": ""} if instance else None
        form = ReviewForm(instance=instance, classificacao_ia=ia_class, initial=initial)

    termo_buscado = next((c.termo_buscado for c in classificacoes if c.termo_buscado), "")

    ctx = {
        "doc": doc,
        "form": form,
        "classificacao_atual": classificacao_atual,
        "existente": instance,
        "eh_duvidoso": eh_duvidoso,
        "decisao_concordante": form.decisao_concordante(),
        "paginas_ato": _paginas_do_ato(doc, classificacoes),
        "termo_buscado": termo_buscado,
        "querystring": querystring,
        "tem_filtro": tem_filtro,
        "lista_url": lista_url,
        "anterior_url": _url_com_filtro("reviews:review", document_id=anterior_id) if anterior_id else "",
        "proximo_url": _url_com_filtro("reviews:review", document_id=proximo_id) if proximo_id else "",
    }
    # "form" acima e o ReviewForm (decisao humana); o painel de metadados usa "metadata_form"
    # (chave separada, ver apps.documents.forms.metadata_panel_context) para nao colidir.
    if instance and instance.eh_relevante:
        ctx.update(metadata_panel_context(doc, request=request))
    return render(request, "reviews/review.html", ctx)
