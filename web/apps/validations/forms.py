from django import forms

from .models import BlindItem


class SessionConfigForm(forms.Form):
    tamanho_amostra = forms.IntegerField(
        min_value=30,
        max_value=300,
        initial=150,
        label="Tamanho da amostra",
        help_text="Múltiplo de 3. Será dividido igualmente entre relevantes, duvidosos e irrelevantes.",
        widget=forms.NumberInput(attrs={
            "class": "t-input",
            "step": "3",
            "style": "max-width:160px;",
        }),
    )
    aproveitou_avaliados = forms.BooleanField(
        required=False,
        label="Aproveitar avaliações anteriores",
        help_text=(
            "Reutiliza revisões que você já fez. "
            "Atenção: marcar esta opção pode introduzir viés nos resultados, "
            "pois as avaliações anteriores não foram feitas em condições cegas."
        ),
    )

    def clean_tamanho_amostra(self):
        val = self.cleaned_data["tamanho_amostra"]
        return val - (val % 3)


class BlindReviewForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Sem a opcao vazia ("---------") que o ModelForm gera para campos blank:
        # os radios devem ser exatamente as 4 decisoes (atalhos 1-4).
        self.fields["decisao_humana"].choices = BlindItem.Decisao.choices

    class Meta:
        model = BlindItem
        fields = ("decisao_humana", "observacao")
        widgets = {
            "decisao_humana": forms.RadioSelect,
            "observacao": forms.Textarea(attrs={
                "class": "t-input",
                "rows": 3,
                "placeholder": "Descreva o motivo da sua decisão (obrigatório, mín. 10 caracteres).",
                "required": True,
            }),
        }

    def clean_observacao(self):
        val = (self.cleaned_data.get("observacao") or "").strip()
        if len(val) < 10:
            raise forms.ValidationError("A observação deve ter pelo menos 10 caracteres.")
        return val

    def clean_decisao_humana(self):
        val = self.cleaned_data.get("decisao_humana")
        if not val:
            raise forms.ValidationError("Selecione uma opção.")
        return val
