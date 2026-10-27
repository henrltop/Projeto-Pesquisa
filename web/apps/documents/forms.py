from datetime import date

from django import forms

from apps.documents.templatetags.documents_extras import data_abnt, data_br, mes_abnt
from apps.searches.models import SearchJob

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


# Cabecalho das 14 colunas, na mesma ordem de _dados_exportacao(). Usado no CSV da
# exportacao por busca (apps.documents.views.exportar_csv); o botao "Copiar Informacoes"
# de um documento so copia os valores, sem cabecalho.
COLUNAS_EXPORTACAO = (
    "Nomenclatura/Tipo",
    "Numero de identificacao",
    "Local e data de emissao",
    "Esfera legislativa",
    "Esfera de abrangencia/destinacao",
    "Ente emissor",
    "Ente emissor assinante",
    "Ementa (Sumula/Epigrafe/Preambulo)",
    "Resumo descritivo/Verbete do pesquisador",
    "Elementos tematicos do conteudo",
    "Veiculo de publicacao",
    "Link oficial",
    "Link no LEX",
    "Bolsista",
)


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


_LIMITE_TENTATIVAS_METADADOS = 10  # 10 x 2s = 20s de polling antes de desistir e mostrar o botao manual


def metadata_panel_context(doc, *, form=None, request=None):
    """Contexto do painel de metadados (usado no detalhe, na fila de revisao e nas respostas HTMX).

    aguardando_metadados/proxima_tentativa: controlam o polling HTMX do painel enquanto a
    geracao automatica dispara na aprovacao (apps.reviews.views.review_document ->
    apps.core.dispatcher.dispatch_gerar_metadados) ainda nao terminou. tentativas vem do
    querystring de cada poll (ver apps.documents.views.metadata_panel); comeca em 0 no
    primeiro carregamento da pagina, que nao tem esse parametro. Depois do limite, desiste
    de pollar e volta a mostrar o botao manual "Gerar dados com IA" (cobre o caso de o
    revisor nao ter chave de IA configurada, onde a task nunca vai gerar nada).
    """
    metadata = getattr(doc, "metadata", None)
    if form is None:
        form = DocumentMetadataForm(instance=metadata)

    review = doc.review_final
    eh_relevante = bool(review and review.eh_relevante)
    tentativas = 0
    if request is not None:
        bruto = request.GET.get("tentativas", "0")
        tentativas = int(bruto) if bruto.isdigit() else 0
    aguardando_metadados = metadata is None and eh_relevante and tentativas < _LIMITE_TENTATIVAS_METADADOS

    # Aviso: a geracao roda no mesmo worker Celery do pipeline de busca (concurrency=1, ver
    # deploy/celery-iomat.service) — se uma busca grande estiver rodando, a tarefa desta
    # aprovacao fica na fila atras dela. So vale computar enquanto a pill de espera aparece.
    busca_em_andamento = aguardando_metadados and SearchJob.objects.filter(
        status__in=(SearchJob.Status.PENDENTE, SearchJob.Status.EXTRAINDO, SearchJob.Status.CLASSIFICANDO),
    ).exists()

    return {
        "doc": doc,
        "metadata": metadata,
        "metadata_form": form,
        "dados_exportacao": _dados_exportacao(doc, metadata, request=request),
        "citacao_abnt": _citacao_abnt(doc, metadata, request=request),
        "aguardando_metadados": aguardando_metadados,
        "proxima_tentativa": tentativas + 1,
        "busca_em_andamento": busca_em_andamento,
        "pendente_publicacao": eh_relevante and metadata is None,
    }


def _identificacao_ato(metadata) -> str:
    """Numero/tipo do ato para a citacao ABNT.

    numero_identificacao ja vem, em boa parte dos documentos reais, com a data de emissao
    embutida (ex.: "Portaria nº 210 de 07 de dezembro de 2004"); em outros vem so o numero,
    com data_emissao separado (ex.: "Decreto nº 5.050"). Por isso so somamos data_emissao
    quando cai no fallback de tipo_ato (sem numero_identificacao) — nunca depois de um
    numero_identificacao ja preenchido, para nao duplicar a data.
    """
    numero = (metadata.numero_identificacao if metadata else "").strip()
    if numero:
        return numero
    tipo = (metadata.tipo_ato if metadata else "").strip()
    data_emissao = (metadata.data_emissao if metadata else "").strip()
    if tipo and data_emissao:
        return f"{tipo}, de {data_emissao}"
    return tipo


def _juntar_frases(*partes: str) -> str:
    """Junta frases com '. ', sem duplicar o ponto final quando a frase ja termina em um
    (comum em 'ementa', copiada/redigida com pontuacao propria). Sempre fecha com um unico
    ponto no final.
    """
    limpas = [p.strip().rstrip(".").strip() for p in partes if p and p.strip()]
    if not limpas:
        return ""
    return ". ".join(limpas) + "."


def _citacao_abnt(doc, metadata, *, request=None) -> "str | None":
    """Citacao no padrao ABNT (NBR 6023) para atos legislativos, para citar o documento em
    trabalhos academicos — distinta de dados_exportacao (planilha de pesquisa). Mesmo
    criterio de acesso do botao 'Copiar Informacoes': None se o documento nao foi aprovado
    na revisao humana (Review.eh_relevante).
    """
    review = doc.review_final
    if not (review and review.eh_relevante):
        return None

    ente = (metadata.ente_emissor if metadata else "").strip()
    identificacao = _identificacao_ato(metadata)
    ementa = (metadata.ementa if metadata else "").strip()

    veiculo = ", ".join(p for p in ("Diário Oficial do Estado de Mato Grosso (IOMAT)", doc.nome_edicao) if p)
    publicacao = ", ".join(p for p in (veiculo, data_abnt(doc.data_pub)) if p)
    if doc.pagina:
        publicacao = f"{publicacao}, p. {doc.pagina}" if publicacao else f"p. {doc.pagina}"

    corpo = _juntar_frases(ente, identificacao, ementa, publicacao)

    link = request.build_absolute_uri(doc.get_absolute_url()) if request else doc.get_absolute_url()
    hoje = date.today()
    acesso = mes_abnt(hoje.day, hoje.month, hoje.year)
    return f"{corpo} Disponível em: {link}. Acesso em: {acesso}."


def dados_exportacao(doc, *, request=None):
    """Linha de exportacao de um documento ja carregado (mesmas 14 colunas do painel).

    None quando o documento nao foi aprovado na revisao humana. Conveniencia para quem
    tem o Document em maos e nao o contexto do painel — ver exportar_csv.
    """
    return _dados_exportacao(doc, getattr(doc, "metadata", None), request=request)
