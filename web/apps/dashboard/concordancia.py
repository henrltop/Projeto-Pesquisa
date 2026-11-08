"""Concordancia IA x humano por mes, para a secao do painel (dashboard/home.html).

Duas modalidades, cada uma com um grafico "todos os modelos" e, quando houver mais de
um modelo, um grafico por modelo:

- revisao: Review x classificacao da IA. O revisor ve a sugestao da IA ao decidir, entao
  a concordancia pode sair inflada (ancoragem).
- cega: BlindItem SORTEADO — o humano decide sem ver a IA. Itens REAPROVEITADOS sao
  copias de revisoes normais (nao sao cegos) e ficam de fora.

Relevancia binaria pelas mesmas regras de BlindItem (_binario_humano / _binario_ia). O
modelo vem da classificacao do documento vigente na data da decisao (revisao) ou da
criacao da sessao (cega) — BlindItem so guarda a categoria, nao o modelo.

A geometria dos SVGs e calculada aqui; o template so desenha.
"""
from __future__ import annotations

import bisect
import math
from collections import defaultdict

from django.utils import timezone
from django.utils.text import slugify

from apps.documents.models import Classification
from apps.reviews.models import Review
from apps.validations.models import BlindItem

# Abaixo disso o % do mes e pouco confiavel: o ponto sai vazado e o tooltip avisa.
AMOSTRA_MINIMA = 5

_MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
_MESES_EXTENSO = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)

_MODALIDADES = {
    "revisao": {
        "nome": "Revisão",
        "nota": "O revisor via a sugestão da IA ao decidir, o que pode inflar a concordância.",
    },
    "cega": {
        "nome": "Validação cega",
        "nota": "O humano decidiu sem ver a IA. Itens reaproveitados de revisões anteriores ficam de fora.",
    },
}

# Grafico principal (viewBox) e miniatura dos cartoes.
_W, _H = 640, 240
_ESQ, _DIR, _TOPO, _BASE = 44, 52, 14, 30
_MINI_W, _MINI_H, _MINI_PAD = 120, 36, 5


class _Classificacoes:
    """Classificacao vigente de cada documento numa data (a mais recente ate ela)."""

    def __init__(self, doc_ids):
        self._por_doc: dict[int, list] = defaultdict(list)
        for c in (
            Classification.objects.filter(document_id__in=set(doc_ids))
            .only("document_id", "classificacao", "modelo_ia", "created_at")
            .order_by("created_at")
        ):
            self._por_doc[c.document_id].append(c)

    def vigente(self, doc_id, data):
        lista = self._por_doc.get(doc_id) or []
        if not lista:
            return None
        i = bisect.bisect_right([c.created_at for c in lista], data)
        # Sem nenhuma anterior a data, usa a primeira que existir.
        return lista[i - 1] if i else lista[0]


def _avaliacoes():
    """(modalidade, modelo, mes, concordou) de cada decisao humana com IA comparavel."""
    reviews = list(Review.objects.only("document_id", "decisao", "created_at"))
    cegos = list(
        BlindItem.objects.filter(fonte=BlindItem.Fonte.SORTEADO)
        .exclude(concordancia=None).exclude(reviewed_at=None)
        .select_related("session")
        .only("document_id", "concordancia", "reviewed_at", "session__created_at")
    )
    classificacoes = _Classificacoes([r.document_id for r in reviews] + [b.document_id for b in cegos])

    for r in reviews:
        c = classificacoes.vigente(r.document_id, r.created_at)
        if c is None:
            continue
        concordou = BlindItem._binario_humano(r.decisao) == BlindItem._binario_ia(c.classificacao)
        yield "revisao", c.modelo_ia or "desconhecido", _mes(r.created_at), concordou

    for b in cegos:
        c = classificacoes.vigente(b.document_id, b.session.created_at)
        yield "cega", (c.modelo_ia if c else "") or "desconhecido", _mes(b.reviewed_at), bool(b.concordancia)


def _mes(data) -> tuple[int, int]:
    local = timezone.localtime(data)
    return local.year, local.month


def montar_concordancia() -> dict:
    """Contexto da secao: lista de graficos e qual abre como principal."""
    contagem: dict[tuple, dict] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    modelos: dict[str, set] = defaultdict(set)
    for modalidade, modelo, mes, concordou in _avaliacoes():
        modelos[modalidade].add(modelo)
        for chave in ((modalidade, None), (modalidade, modelo)):
            contagem[chave][mes][0] += 1
            contagem[chave][mes][1] += int(concordou)

    graficos = []
    for modalidade in ("revisao", "cega"):
        graficos.append(_grafico(modalidade, None, contagem.get((modalidade, None), {})))
    for modalidade in ("revisao", "cega"):
        # Com um modelo so, o grafico dele seria identico ao "todos os modelos".
        if len(modelos[modalidade]) > 1:
            for modelo in sorted(modelos[modalidade]):
                graficos.append(_grafico(modalidade, modelo, contagem[(modalidade, modelo)]))

    cega = next(g for g in graficos if g["slug"] == "cega-todos")
    principal = "cega-todos" if cega["n_total"] else "revisao-todos"
    return {"graficos": graficos, "principal": principal, "amostra_minima": AMOSTRA_MINIMA}


def _grafico(modalidade, modelo, por_mes) -> dict:
    info = _MODALIDADES[modalidade]
    n_total = sum(n for n, _ in por_mes.values())
    ok_total = sum(ok for _, ok in por_mes.values())
    grafico = {
        "slug": f"{modalidade}-{slugify(modelo) if modelo else 'todos'}",
        "titulo": f"{info['nome']} · {modelo or 'todos os modelos'}",
        "nota": info["nota"],
        "modalidade": modalidade,
        "n_total": n_total,
        "ok_total": ok_total,
        "pct_total": round(100 * ok_total / n_total) if n_total else None,
        "viewbox": f"0 0 {_W} {_H}",
        "mini_viewbox": f"0 0 {_MINI_W} {_MINI_H}",
    }
    if not por_mes:
        return grafico

    meses = _meses_continuos(min(por_mes), max(por_mes))
    pontos = []
    for i, mes in enumerate(meses):
        if mes not in por_mes:
            continue
        n, ok = por_mes[mes]
        pontos.append({
            "i": i,
            "mes": mes,
            "rotulo": f"{_MESES[mes[1] - 1]}/{str(mes[0])[2:]}",
            "rotulo_extenso": f"{_MESES_EXTENSO[mes[1] - 1]} de {mes[0]}",
            "n": n,
            "ok": ok,
            "pct": round(100 * ok / n),
            "pequeno": n < AMOSTRA_MINIMA,
        })

    plot_w, plot_h = _W - _ESQ - _DIR, _H - _TOPO - _BASE
    x = _escala_x(len(meses), _ESQ, plot_w)
    y = lambda pct: _TOPO + (1 - pct / 100) * plot_h  # noqa: E731
    for p in pontos:
        p["x"], p["y"] = round(x(p["i"]), 1), round(y(p["pct"]), 1)

    # Faixa de hover por mes: de meio caminho ate o vizinho, na altura toda do grafico.
    passo = plot_w / (len(meses) - 1) if len(meses) > 1 else plot_w
    for p in pontos:
        p["hit_x"] = round(max(_ESQ, p["x"] - passo / 2), 1)
        p["hit_w"] = round(min(_ESQ + plot_w, p["x"] + passo / 2) - p["hit_x"], 1)

    mini_x = _escala_x(len(meses), _MINI_PAD, _MINI_W - 2 * _MINI_PAD)
    mini_y = lambda pct: _MINI_PAD + (1 - pct / 100) * (_MINI_H - 2 * _MINI_PAD)  # noqa: E731

    rotulo_cada = max(1, math.ceil(len(meses) / 8))
    ultimo = pontos[-1]
    grafico.update({
        "pontos": pontos,
        "linhas": _trechos(pontos, lambda p: (p["x"], p["y"])),
        "mini_linhas": _trechos(pontos, lambda p: (round(mini_x(p["i"]), 1), round(mini_y(p["pct"]), 1))),
        "mini_fim": {"x": round(mini_x(ultimo["i"]), 1), "y": round(mini_y(ultimo["pct"]), 1)},
        "grade": [{"pct": v, "y": round(y(v), 1)} for v in (0, 25, 50, 75, 100)],
        "eixo_x": [
            {"x": round(x(i), 1), "rotulo": f"{_MESES[m[1] - 1]}/{str(m[0])[2:]}"}
            for i, m in enumerate(meses) if i % rotulo_cada == 0 or i == len(meses) - 1
        ],
        "ultimo": ultimo,
        "esq": _ESQ, "dir_x": _W - _DIR, "topo": _TOPO, "base_y": _H - _BASE, "altura": plot_h,
    })
    return grafico


def _meses_continuos(inicio, fim) -> list[tuple[int, int]]:
    meses, (ano, mes) = [], inicio
    while (ano, mes) <= fim:
        meses.append((ano, mes))
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return meses


def _escala_x(qtd, inicio, largura):
    if qtd <= 1:
        return lambda i: inicio + largura / 2
    return lambda i: inicio + i * largura / (qtd - 1)


def _trechos(pontos, coord) -> list[str]:
    """Polylines so entre meses consecutivos com dados — mes sem avaliacao quebra a linha
    em vez de ligar os vizinhos como se houvesse dado no meio."""
    trechos, atual, anterior = [], [], None
    for p in pontos:
        if anterior is not None and p["i"] != anterior + 1:
            trechos.append(atual)
            atual = []
        atual.append(p)
        anterior = p["i"]
    trechos.append(atual)
    return [" ".join(f"{cx},{cy}" for cx, cy in map(coord, t)) for t in trechos if len(t) > 1]
