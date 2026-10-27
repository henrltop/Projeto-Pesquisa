import re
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
    link_lex = doc.url_publica(request)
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


_MESES_EXTENSO = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)
_RE_DATA_EXTENSO = re.compile(r"^(\d{1,2})\s+de\s+([^\W\d_]+)\s+(?:de\s+)?(\d{4})$", re.IGNORECASE)
_RE_DATA_NUMERICA = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_RE_MUNICIPIO = re.compile(r"(?:Prefeitura|C[âa]mara)\s+Municipal\s+de\s+([^/;,]+)", re.IGNORECASE)
_RE_EDICAO = re.compile(r"^Edi[çc][ãa]o\s+(.+)$", re.IGNORECASE)


def _jurisdicao(ente: str) -> str:
    """Jurisdicao (NBR 6023, legislacao): o municipio quando o ente e uma prefeitura/camara
    municipal; o estado nos demais casos. Em orgao composto ("Camara Municipal de X /
    Prefeitura..."), vale o primeiro municipio citado."""
    municipal = _RE_MUNICIPIO.search(ente)
    if municipal:
        return municipal.group(1).strip().upper()
    return "MATO GROSSO"


def _orgao(ente: str) -> str:
    """Orgao emissor depois da jurisdicao. Omitido quando e so o governo do estado, que ja
    esta dito pela propria jurisdicao ("MATO GROSSO.")."""
    if ente.casefold() == "governo do estado de mato grosso":
        return ""
    return ente


def _data_ato(data_emissao: str) -> str:
    """Normaliza data_emissao para 'D de mes de AAAA' (mes minusculo, sem zero a esquerda).

    A IA devolve formatos variados: "09 de Junho de 2004", "14 de Janeiro 1976",
    "01/12/2003". Fora desses padroes, devolve o texto como veio.
    """
    texto = data_emissao.strip()
    extenso = _RE_DATA_EXTENSO.match(texto)
    if extenso:
        dia, mes, ano = extenso.groups()
        return f"{int(dia)} de {mes.lower()} de {ano}"
    numerica = _RE_DATA_NUMERICA.match(texto)
    if numerica:
        dia, mes, ano = (int(p) for p in numerica.groups())
        if 1 <= mes <= 12:
            return f"{dia} de {_MESES_EXTENSO[mes - 1]} de {ano}"
    return texto


def _tem_data(texto: str) -> bool:
    """numero_identificacao ja traz a data embutida? (ex.: "Portaria nº 210 de 07 de
    dezembro de 2004", "Ata ... realizada em 30 de abril de 1993")."""
    minusculo = texto.casefold()
    return any(mes in minusculo for mes in _MESES_EXTENSO) or bool(re.search(r"\d{1,2}/\d{1,2}/\d{4}", texto))


def _identificacao_ato(metadata) -> str:
    """Ato e data para a citacao ABNT ("Decreto nº 5.050, de 18 de setembro de 2002").

    numero_identificacao ja vem, em parte dos documentos reais, com a data de emissao
    embutida; em outros vem so o numero, com data_emissao separado. Por isso a data so e
    somada quando o numero ainda nao a traz, para nao duplicar. Sem numero_identificacao,
    cai no tipo_ato. data_emissao e a data do ATO — nunca substituida pela data_pub.
    """
    numero = (metadata.numero_identificacao if metadata else "").strip()
    tipo = (metadata.tipo_ato if metadata else "").strip()
    data = _data_ato(metadata.data_emissao if metadata else "")
    ato = numero or tipo
    if ato and data and not _tem_data(ato):
        return f"{ato}, de {data}"
    return ato


def _edicao_abnt(nome_edicao: str) -> str:
    """"Edição 24894" -> "ed. 24894"; "Edição Extra" -> "ed. extra"."""
    edicao = _RE_EDICAO.match((nome_edicao or "").strip())
    if not edicao:
        return (nome_edicao or "").strip()
    numero = edicao.group(1).strip()
    return f"ed. {numero if numero[:1].isdigit() else numero.lower()}"


def _publicacao_abnt(doc) -> str:
    """Dados da publicacao no Diario Oficial, no formato da citacao ABNT. Reaproveitado na
    ficha exportada (apps.documents.fichas), para as duas dizerem exatamente o mesmo."""
    return ", ".join(p for p in (
        "Diário Oficial do Estado de Mato Grosso (IOMAT)",
        "Cuiabá",
        _edicao_abnt(doc.nome_edicao),
        f"p. {doc.pagina}" if doc.pagina else "",
        data_abnt(doc.data_pub),
    ) if p)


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

    # NBR 6023 (legislacao): JURISDICAO. Orgao. Ato, de data. Ementa. Dados da publicacao.
    ente = (metadata.ente_emissor if metadata else "").strip()
    identificacao = _identificacao_ato(metadata)
    ementa = (metadata.ementa if metadata else "").strip()

    corpo = _juntar_frases(_jurisdicao(ente), _orgao(ente), identificacao, ementa, _publicacao_abnt(doc))

    link = doc.url_publica(request)
    hoje = date.today()
    acesso = mes_abnt(hoje.day, hoje.month, hoje.year)
    return f"{corpo} Disponível em: {link}. Acesso em: {acesso}."


def dados_exportacao(doc, *, request=None):
    """Linha de exportacao de um documento ja carregado (mesmas 14 colunas do painel).

    None quando o documento nao foi aprovado na revisao humana. Conveniencia para quem
    tem o Document em maos e nao o contexto do painel — ver exportar_csv.
    """
    return _dados_exportacao(doc, getattr(doc, "metadata", None), request=request)
