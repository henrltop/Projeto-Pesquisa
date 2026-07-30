from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from .models import UserProfile


class DeveloperForm(forms.Form):
    provider = forms.ChoiceField(
        label="Provedor",
        choices=UserProfile.Provider.choices,
        widget=forms.RadioSelect,
    )
    # CharField (nao URLField) + TextInput (nao type=url): a validacao nativa do
    # navegador num campo type=url ESCONDIDO (provider=OpenAI) travava o submit
    # quando o autofill punha lixo aqui ("invalid form control is not focusable").
    # A URL e validada no clean() SO quando o provider e OpenWebUI.
    openwebui_base_url = forms.CharField(
        label="URL base do OpenWebUI",
        required=False,
        widget=forms.TextInput(attrs={
            "placeholder": "https://openwebui.exemplo.com",
            "class": "form-input",
            "autocomplete": "off",
            "inputmode": "url",
        }),
        help_text="Somente para OpenWebUI. Ex.: https://seu-servidor/ (sem /api no final).",
    )
    api_key = forms.CharField(
        label="Chave de API",
        required=False,
        widget=forms.PasswordInput(attrs={
            "placeholder": "Cole aqui a chave (deixe em branco para manter a atual)",
            "autocomplete": "off",
            "class": "form-input",
        }),
    )
    modelo_selecionado = forms.CharField(
        label="Modelo",
        required=False,
        widget=forms.HiddenInput(),
    )
    ver_respostas_brutas = forms.BooleanField(
        label="Ver respostas brutas da IA",
        required=False,
        help_text="Mostra o JSON cru que o modelo devolveu (para conferir veracidade). "
                  "As respostas brutas são sempre salvas; isto só muda a exibição.",
    )

    def clean(self):
        cleaned = super().clean()
        provider = cleaned.get("provider")
        base_url = (cleaned.get("openwebui_base_url") or "").strip()
        if provider == UserProfile.Provider.OPENWEBUI:
            if not base_url:
                self.add_error("openwebui_base_url", "Obrigatório para OpenWebUI.")
            else:
                try:
                    URLValidator(schemes=["http", "https"])(base_url)
                except ValidationError:
                    self.add_error("openwebui_base_url", "Informe uma URL válida (http:// ou https://).")
                else:
                    cleaned["openwebui_base_url"] = base_url
        else:
            # OpenAI: a URL do OpenWebUI e irrelevante. Descarta qualquer valor
            # (inclusive lixo de autofill) para nao travar o salvamento.
            cleaned["openwebui_base_url"] = ""
        return cleaned
