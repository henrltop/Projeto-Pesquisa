from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.documents.forms import metadata_panel_context
from apps.documents.models import Classification, Document
from apps.documents.views import _paginas_do_ato

from .forms import ReviewForm, panel_context
from .models import Review
from .queries import fila_pendentes_qs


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

    if request.method == "POST":
        form = ReviewForm(request.POST, instance=instance, classificacao_ia=ia_class)
        if form.is_valid():
            review = form.save(commit=False)
            review.document = doc
            review.revisor = request.user
            review.save()
            # Validacao inline (HTMX): devolve so o painel atualizado, sem trocar de pagina.
            if request.htmx:
                return render(request, "_partials/_review_panel_htmx.html", panel_context(doc, request=request))
            messages.success(request, f"Documento marcado como {review.get_decisao_display().lower()}.")
            # Duvidoso segue o fluxo de fila (avanca para o proximo pendente).
            # "Validar" de um nao-duvidoso volta para o proprio documento.
            if eh_duvidoso:
                proximo = fila_pendentes_qs().exclude(pk=doc.pk).first()
                if proximo:
                    return redirect("reviews:review", document_id=proximo.pk)
                messages.info(request, "Fila de revisão zerada. Bom trabalho!")
                return redirect("reviews:queue")
            return redirect(doc.get_absolute_url())
        elif request.htmx:
            # Invalido via HTMX (ex.: discordou sem justificar): devolve o painel com o erro.
            return render(request, "_partials/_review_panel_htmx.html", panel_context(doc, form=form, request=request))
    else:
        form = ReviewForm(instance=instance, classificacao_ia=ia_class)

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
    }
    # "form" acima e o ReviewForm (decisao humana); o painel de metadados usa "metadata_form"
    # (chave separada, ver apps.documents.forms.metadata_panel_context) para nao colidir.
    if instance and instance.eh_relevante:
        ctx.update(metadata_panel_context(doc, request=request))
    return render(request, "reviews/review.html", ctx)
