"""Fabricas de dados para os testes: criam usuario, busca, documento, classificacao,
revisao e metadados em uma linha, com valores padrao validos."""
from __future__ import annotations

import itertools
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.documents.models import Classification, Document, DocumentMetadata
from apps.reviews.models import Review
from apps.searches.models import SearchJob

_seq = itertools.count(1)


def usuario(nome: str | None = None, **campos):
    nome = nome or f"pesquisador{next(_seq)}"
    return get_user_model().objects.create_user(username=nome, password="senha-de-teste", **campos)


def busca(criado_por, termo: str = "formação profissional", **campos) -> SearchJob:
    campos.setdefault("ano_inicio", 2001)
    campos.setdefault("ano_fim", 2001)
    return SearchJob.objects.create(criado_por=criado_por, termo=termo, **campos)


def documento(**campos) -> Document:
    n = next(_seq)
    campos.setdefault("edicao_id", str(10000 + n))
    campos.setdefault("pagina", 4)
    campos.setdefault("ano", 2001)
    campos.setdefault("nome_edicao", f"Edição {campos['edicao_id']}")
    campos.setdefault("data_pub", "2001-05-10")
    campos.setdefault("texto_bruto", f"Texto OCR do documento {n}.")
    return Document.objects.create(**campos)


def classificacao(doc: Document, classe: str = "relevante", *, busca: SearchJob | None = None,
                  modelo: str = "gpt-6-luna", minutos_atras: int = 0, **campos) -> Classification:
    campos.setdefault("tipo_ato", "Portaria")
    campos.setdefault("justificativa", "Trata de curso técnico.")
    campos.setdefault("termo_buscado", busca.termo if busca else "formação profissional")
    c = Classification.objects.create(document=doc, search_job=busca, classificacao=classe,
                                      modelo_ia=modelo, **campos)
    if minutos_atras:
        # created_at e auto_now_add: ajusta depois para controlar qual e a "mais recente".
        Classification.objects.filter(pk=c.pk).update(created_at=timezone.now() - timedelta(minutes=minutos_atras))
        c.refresh_from_db()
    return c


def revisao(doc: Document, revisor, decisao: str = "aprovado", comentario: str = "") -> Review:
    return Review.objects.create(document=doc, revisor=revisor, decisao=decisao, comentario=comentario)


def metadados(doc: Document, **campos) -> DocumentMetadata:
    padrao = {
        "tipo_ato": "Portaria",
        "numero_identificacao": "Portaria nº 45/2022",
        "data_emissao": "05/03/2022",
        "local_emissao": "Cuiabá",
        "esfera_legislativa": "estadual",
        "ente_emissor": "Secretaria de Estado de Educação",
        "ementa": "Dispõe sobre o curso técnico.",
        "resumo_verbete": "Autoriza o funcionamento de um curso técnico em Contabilidade.",
        "gerado_por_ia": True,
        "modelo_ia": "gpt-6-luna",
        "tokens_input": 1000,
        "tokens_output": 100,
    }
    padrao.update(campos)
    return DocumentMetadata.objects.create(document=doc, **padrao)


def dinheiro(valor: str) -> Decimal:
    return Decimal(valor)
