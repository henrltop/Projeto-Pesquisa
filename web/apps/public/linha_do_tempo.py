"""Linha do tempo da legislacao: secao da home publica (templates/public/_linha_do_tempo.html).

So entram os documentos que ja tem pagina publica (revisao humana favoravel + metadados),
os mesmos de /documentos/<id>/. Os marcos nacionais sao referencias fixas, sem link, e so
aparecem quando nao ha filtro de tipo nem de palavra (nao sao atos do corpus).

Filtros (querystring da home): decada (1990), tipo (grupo de TIPOS) e q (palavra). O
conjunto e pequeno (centenas de atos), entao a filtragem e feita em Python, sem depender
de recursos especificos do banco (ex.: busca sem acento).
"""
from __future__ import annotations

import datetime as dt
import unicodedata
from collections import Counter

from apps.core.links import descricao_curta
from apps.documents.queries import documentos_publicos_qs

# Grupos de tipo de ato do filtro. O tipo_ato vem da IA com variacoes (acento, caixa,
# "Lei Complementar"...): o grupo sai do prefixo, sem acento.
TIPOS = (
    ("lei", "Lei"),
    ("decreto", "Decreto"),
    ("resolucao", "Resolução"),
    ("portaria", "Portaria"),
    ("parecer", "Parecer"),
    ("outros", "Outros"),
)
_PREFIXOS = (("lei", "lei"), ("decreto", "decreto"), ("resolu", "resolucao"),
             ("portaria", "portaria"), ("parecer", "parecer"))

# Marcos da legislacao educacional nacional usados como referencia na pesquisa.
MARCOS = (
    (dt.date(1961, 12, 20), "Lei nº 4.024/1961 — primeira Lei de Diretrizes e Bases da Educação"),
    (dt.date(1971, 8, 11), "Lei nº 5.692/1971 — diretrizes e bases do ensino de 1º e 2º graus"),
    (dt.date(1988, 10, 5), "Constituição Federal de 1988"),
    (dt.date(1996, 12, 20), "Lei nº 9.394/1996 — Lei de Diretrizes e Bases da Educação"),
    (dt.date(2008, 12, 29), "Lei nº 11.892/2008 — cria os Institutos Federais"),
)

_FORMATOS_DATA = ("%Y-%m-%d", "%d/%m/%Y")


def _sem_acento(texto: str | None) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn"
    ).lower()


def grupo_do_tipo(tipo_ato: str | None) -> str:
    t = _sem_acento(tipo_ato).strip()
    for prefixo, grupo in _PREFIXOS:
        if t.startswith(prefixo):
            return grupo
    return "outros"


def _data(doc) -> tuple[dt.date, bool]:
    """(data, exata): data de publicacao no Diario (confiavel); sem ela, 1º de janeiro do
    ano so para ordenar -- a tela mostra so o ano."""
    for formato in _FORMATOS_DATA:
        try:
            return dt.datetime.strptime((doc.data_pub or "").strip(), formato).date(), True
        except ValueError:
            continue
    return dt.date(doc.ano, 1, 1), False


def _item(doc) -> dict:
    m = doc.metadata
    titulo = (
        m.numero_identificacao.strip()
        or m.tipo_ato.strip()
        or f"{doc.nome_edicao or f'Edição {doc.edicao_id}'}, pág. {doc.pagina}"
    )
    data, data_exata = _data(doc)
    return {
        "tipo": "ato",
        "data": data,
        "data_exata": data_exata,
        "ano": doc.ano,
        "titulo": titulo,
        "tipo_ato": m.tipo_ato.strip(),
        "grupo": grupo_do_tipo(m.tipo_ato),
        "descricao": descricao_curta(m.ementa or m.resumo_verbete, 220),
        "ente": m.ente_emissor.strip(),
        "url": doc.get_absolute_url(),
        "_busca": _sem_acento(" ".join((titulo, m.tipo_ato, m.ementa, m.resumo_verbete, m.ente_emissor))),
    }


def _filtros(params) -> tuple[int | None, str, str]:
    decada = (params.get("decada") or "").strip()
    decada = int(decada) if decada.isdigit() and int(decada) % 10 == 0 else None
    tipo = (params.get("tipo") or "").strip()
    tipo = tipo if tipo in dict(TIPOS) else ""
    q = " ".join((params.get("q") or "").split())[:100]
    return decada, tipo, q


def montar_linha_do_tempo(params) -> dict | None:
    """Contexto da secao, ou None se ainda nao ha nenhum documento publico."""
    todos = [_item(doc) for doc in documentos_publicos_qs()]
    if not todos:
        return None

    decada, tipo, q = _filtros(params)
    termos = _sem_acento(q).split()
    itens = [
        i for i in todos
        if (decada is None or decada <= i["ano"] <= decada + 9)
        and (not tipo or i["grupo"] == tipo)
        and all(t in i["_busca"] for t in termos)
    ]
    marcos = [] if (tipo or termos) else [
        {"tipo": "marco", "data": data, "data_exata": True, "ano": data.year, "titulo": titulo}
        for data, titulo in MARCOS
        if decada is None or decada <= data.year <= decada + 9
    ]

    # Por ano; dentro do ano, pela data (o marco vem antes do ato no mesmo dia).
    grupos: list[dict] = []
    for e in sorted(itens + marcos, key=lambda e: (e["ano"], e["data"], e["tipo"] == "ato")):
        if not grupos or grupos[-1]["ano"] != e["ano"]:
            grupos.append({"ano": e["ano"], "entradas": [], "n_atos": 0})
        grupos[-1]["entradas"].append(e)
        grupos[-1]["n_atos"] += e["tipo"] == "ato"

    # Mini-grafico: atos (filtrados) por ano, no eixo fixo de todos os atos publicos, para
    # o eixo nao mudar quando o filtro muda. Barra minima de 8% para o ano com 1 ato aparecer.
    anos = [i["ano"] for i in todos]
    ano_min, ano_max = min(anos), max(anos)
    qtd_anos = ano_max - ano_min + 1
    contagem = Counter(i["ano"] for i in itens)
    maximo = max(contagem.values(), default=0)
    barras = [
        {"ano": a, "n": contagem.get(a, 0),
         "altura": max(8, round(100 * contagem[a] / maximo)) if contagem.get(a) else 0}
        for a in range(ano_min, ano_max + 1)
    ]
    ticks = [
        {"ano": a, "pos": round(100 * (a - ano_min + 0.5) / qtd_anos, 2)}
        for a in range(ano_min, ano_max + 1) if a % 10 == 0
    ]

    grupos_presentes = {i["grupo"] for i in todos}
    return {
        "grupos": grupos,
        "barras": barras,
        "ticks": ticks,
        "total": len(itens),
        "total_geral": len(todos),
        "ano_min": ano_min,
        "ano_max": ano_max,
        "decadas": sorted({(a // 10) * 10 for a in anos}),
        "tipos": [(chave, rotulo) for chave, rotulo in TIPOS if chave in grupos_presentes],
        "filtros": {"decada": decada, "tipo": tipo, "q": q},
        "tem_filtro": bool(decada or tipo or q),
    }
