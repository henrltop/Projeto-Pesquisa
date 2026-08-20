from django import forms

from apps.documents.templatetags.documents_extras import data_br

from .models import DocumentMetadata


class DocumentMetadataForm(forms.ModelForm):
    class Meta:
        model = DocumentMetadata
        fields = (
            "tipo_ato", "numero_identificacao", "local_emissao", "data_emissao",
            "esfera_legislativa", "esfera_abrangencia", "ente_emissor", "ente_emissor_assinante",
            "ementa", "resumo_verbete", "elementos_tematicos",
        )
        widgets = {
            "tipo_ato": forms.TextInput(attrs={"class": "t-input", "style": "width:100%;"}),
            "numero_identificacao": forms.TextInput(attrs={"class": "t-input", "style": "width:100%;"}),
            "local_emissao": forms.TextInput(attrs={"class": "t-input", "style": "width:100%;"}),
            "data_emissao": forms.TextInput(attrs={"class": "t-input", "style": "width:100%;"}),
            "esfera_legislativa": forms.Select(attrs={"class": "t-select"}),
            "esfera_abrangencia": forms.TextInput(attrs={"class": "t-input", "style": "width:100%;"}),
            "ente_emissor": forms.TextInput(attrs={"class": "t-input", "style": "width:100%;"}),
            "ente_emissor_assinante": forms.TextInput(attrs={"class": "t-input", "style": "width:100%;"}),
            "ementa": forms.Textarea(attrs={"class": "form-input", "rows": 2}),
            "resumo_verbete": forms.Textarea(attrs={"class": "form-input", "rows": 3}),
            "elementos_tematicos": forms.Textarea(attrs={"class": "form-input", "rows": 2}),
        }


def _dados_exportacao(doc, metadata, *, request=None):
    """14 colunas para o botão 'Copiar Informações', na ordem exigida pela planilha externa.

    None se o documento nao foi marcado como relevante na revisao humana (Review.eh_relevante).
    """
    review = doc.review_final
    if not (review and review.eh_relevante):
        return None

    def campo(nome):
        return getattr(metadata, nome, "") if metadata else ""

    local_data = ", ".join(p for p in (campo("local_emissao"), campo("data_emissao")) if p)
    esfera_display = (
        metadata.get_esfera_legislativa_display()
        if metadata and metadata.esfera_legislativa else ""
    )
    veiculo = ", ".join(p for p in (doc.nome_edicao, data_br(doc.data_pub)) if p)
    link_lex = request.build_absolute_uri(doc.get_absolute_url()) if request else doc.get_absolute_url()
    bolsista = review.revisor.get_full_name() or review.revisor.username

    return [
        campo("tipo_ato"),
        campo("numero_identificacao"),
        local_data,
        esfera_display,
        campo("esfera_abrangencia"),
        campo("ente_emissor"),
        campo("ente_emissor_assinante"),
        campo("ementa"),
        campo("resumo_verbete"),
        campo("elementos_tematicos"),
        veiculo,
        doc.link_oficial,
        link_lex,
        bolsista,
    ]


def metadata_panel_context(doc, *, form=None, request=None):
    """Contexto do painel de metadados (usado no detalhe, na fila de revisao e nas respostas HTMX)."""
    metadata = getattr(doc, "metadata", None)
    if form is None:
        form = DocumentMetadataForm(instance=metadata)
    return {
        "doc": doc,
        "metadata": metadata,
        "metadata_form": form,
        "dados_exportacao": _dados_exportacao(doc, metadata, request=request),
    }
