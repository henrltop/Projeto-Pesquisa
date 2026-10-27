"""Fichas dos documentos em DOCX, para a diagramacao do livro da pesquisa.

Uma ficha por pagina, so com campos publicos — a mesma whitelist da pagina publica do
documento (apps.documents.views._document_detail_publico): nada de bolsista, assinante,
custo ou dados internos da IA. Citacao e URL vem das mesmas funcoes da pagina publica
(_citacao_abnt, Document.url_publica), para o livro e o site dizerem exatamente o mesmo.

Recebe uma lista de documentos, nao uma busca: quem chama decide de onde eles vem.
"""
from datetime import date
from io import BytesIO

from docx import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from .forms import _citacao_abnt, _data_ato, _publicacao_abnt
from .qr import qr_png
from .templatetags.documents_extras import mes_abnt

_VAZIO = "—"
# Coluna dos rotulos ("Ente emissor", o mais longo, cabe numa linha); o valor fica com o resto.
_LARGURA_ROTULO = Cm(3.2)
# QR da URL publica abaixo do "Acesse:" — lido sem problema impresso nesse tamanho.
_LARGURA_QR = Cm(2.5)


def gerar_fichas_docx(docs, *, titulo: str, request=None) -> bytes:
    """DOCX com uma capa (titulo, data, quantidade) e uma ficha por pagina.

    `docs` ja deve vir filtrado pelo criterio da pagina publica (com metadata e aprovado
    na revisao humana) — ver apps.documents.views._documento_eh_publico.
    """
    arquivo = DocxDocument()
    arquivo.core_properties.title = titulo
    _idioma_pt_br(arquivo)

    hoje = date.today()
    arquivo.add_heading(titulo, level=1)
    total = len(docs)
    arquivo.add_paragraph(
        f"Gerado em {mes_abnt(hoje.day, hoje.month, hoje.year)} · "
        f"{total} ficha{'s' if total != 1 else ''}"
    )

    for doc in docs:
        arquivo.add_page_break()
        _ficha(arquivo, doc, request)

    buffer = BytesIO()
    arquivo.save(buffer)
    return buffer.getvalue()


def _idioma_pt_br(arquivo) -> None:
    """O modelo padrao do python-docx vem em ingles (en-US): o LibreOffice/Word sublinharia
    todo o texto como erro de ortografia. O idioma fica no padrao do documento (docDefaults),
    que nenhum estilo do modelo sobrescreve."""
    arquivo.core_properties.language = "pt-BR"
    rpr = arquivo.styles.element.find(qn("w:docDefaults")).find(qn("w:rPrDefault")).find(qn("w:rPr"))
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:val"), "pt-BR")


def _ficha(arquivo, doc, request) -> None:
    metadata = doc.metadata

    arquivo.add_heading(
        metadata.numero_identificacao.strip() or metadata.tipo_ato.strip() or f"Documento {doc.pk}",
        level=2,
    )

    linhas = (
        ("Tipo do ato", metadata.tipo_ato),
        ("Data do ato", _data_ato(metadata.data_emissao)),
        ("Ente emissor", metadata.ente_emissor),
        ("Local", metadata.local_emissao),
        ("Publicação", _publicacao_abnt(doc)),
    )
    secao = arquivo.sections[-1]
    largura_util = secao.page_width - secao.left_margin - secao.right_margin
    larguras = (_LARGURA_ROTULO, largura_util - _LARGURA_ROTULO)

    tabela = arquivo.add_table(rows=0, cols=2)
    tabela.style = "Table Grid"
    tabela.autofit = False
    # LibreOffice le a largura da grade da tabela; o Word, a de cada celula — define as duas.
    for coluna, largura in zip(tabela.columns, larguras):
        coluna.width = largura
    for rotulo, valor in linhas:
        celulas = tabela.add_row().cells
        for celula, largura in zip(celulas, larguras):
            celula.width = largura
        celulas[0].paragraphs[0].add_run(rotulo).bold = True
        celulas[1].text = (valor or "").strip() or _VAZIO
        celulas[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    _secao(arquivo, "Ementa", metadata.ementa)
    _secao(arquivo, "Resumo", metadata.resumo_verbete)
    _secao(arquivo, "Como citar (ABNT)", _citacao_abnt(doc, metadata, request=request))

    acesso = arquivo.add_paragraph()
    acesso.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    acesso.paragraph_format.space_before = Pt(12)
    url = doc.url_publica(request)
    acesso.add_run("Acesse: ").bold = True
    acesso.add_run(url)
    arquivo.add_picture(BytesIO(qr_png(url)), width=_LARGURA_QR)


def _secao(arquivo, titulo: str, texto: str | None) -> None:
    arquivo.add_heading(titulo, level=3)
    paragrafo = arquivo.add_paragraph((texto or "").strip() or _VAZIO)
    paragrafo.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
