from django import forms

from apps.documents.forms import metadata_panel_context
from apps.documents.models import Classification

from .models import Review


class ReviewForm(forms.ModelForm):
    # Qual decisao humana "concorda" com cada classificacao da IA. Se o revisor
    # escolher decisao diferente desta, ele esta DISCORDANDO e precisa justificar.
    # (Duvidoso nao entra: e uma resolucao, nao um concordar/discordar.)
    CONCORDA_COM_IA = {
        Classification.Classificacao.SUPER_RELEVANTE: Review.Decisao.SUPER_RELEVANTE,
        Classification.Classificacao.RELEVANTE: Review.Decisao.APROVADO,
        Classification.Classificacao.IRRELEVANTE: Review.Decisao.REJEITADO,
    }

    def __init__(self, *args, classificacao_ia=None, **kwargs):
        self.classificacao_ia = classificacao_ia
        super().__init__(*args, **kwargs)

    class Meta:
        model = Review
        fields = ("decisao", "comentario")
        widgets = {
            "decisao": forms.RadioSelect(),
            "comentario": forms.Textarea(attrs={
                "rows": 3, "class": "form-input",
                "placeholder": "Obrigatório apenas se discordar da IA",
            }),
        }

    def decisao_concordante(self):
        """Decisao que representa 'concordo com a IA', ou None se nao se aplica."""
        return self.CONCORDA_COM_IA.get(self.classificacao_ia)

    def clean(self):
        cleaned = super().clean()
        decisao = cleaned.get("decisao")
        comentario = (cleaned.get("comentario") or "").strip()
        concordante = self.decisao_concordante()
        # So exige justificativa quando ha uma classificacao da IA para concordar/discordar
        # E o revisor escolheu algo diferente do "concordo".
        if concordante is not None and decisao and decisao != concordante and not comentario:
            self.add_error(
                "comentario",
                "Justifique ao discordar da classificação da IA.",
            )
        return cleaned


def panel_context(doc, *, request=None):
    """Contexto do painel de revisão humana somente-leitura (usado no detalhe do documento;
    criar/alterar a decisão acontece em reviews:review, ver apps.reviews.views.review_document)."""
    classificacoes = list(doc.classificacoes.all().order_by("-created_at"))
    classificacao_atual = classificacoes[0] if classificacoes else None
    existente = doc.reviews.order_by("-created_at").first()
    ctx = {
        "doc": doc,
        "existente": existente,
        "classificacao_atual": classificacao_atual,
    }
    if existente and existente.eh_relevante:
        ctx.update(metadata_panel_context(doc, request=request))
    return ctx
