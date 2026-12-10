"""Imagem de previa (og:image) da pagina publica de um documento: o cartao que aparece ao
compartilhar o link no WhatsApp/Telegram/e-mail.

E um recorte 1200x630 (formato de "imagem grande" das redes) da pagina do Diario onde o
ato esta. Procura o numero do ato na pagina para enquadrar o proprio ato; se nao achar
(pagina escaneada sem texto, numero escrito de outro jeito), usa o topo da pagina.

Usa o pdfplumber (que ja renderiza com o pypdfium2) e o Pillow, dependencias que o
projeto ja tem. A imagem fica em MEDIA_ROOT/previas e e servida pelo Django
(apps.documents.views.document_previa), porque o proxy do IFMT nao encaminha /media/.
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

from django.conf import settings

LARGURA, ALTURA = 1200, 630
# Com o ato encontrado, o recorte cobre metade da largura da pagina (mais legivel que a
# pagina inteira, que no Diario tem varias colunas) e comeca um pouco acima do titulo.
FRACAO_LARGURA = 0.5
MARGEM_ACIMA = 0.08


def caminho_previa(doc) -> Path:
    return Path(settings.MEDIA_ROOT) / "previas" / f"doc_{doc.pk}_p{doc.pagina}.jpg"


def _padroes(titulo: str) -> list[str]:
    """Regex para achar o ato na pagina: o titulo inteiro (espacos flexiveis) e, se nao
    der, so o numero (ex.: "014/06"), que sobrevive a "nº" x "N°" x "N.º"."""
    padroes = []
    palavras = (titulo or "").split()
    if palavras:
        padroes.append(r"\s*".join(re.escape(p) for p in palavras))
    numero = re.search(r"\d+(?:[./-]\d+)+", titulo or "")
    if numero:
        padroes.append(re.escape(numero.group()))
    return padroes


def caixa_do_recorte(pagina, titulo: str) -> tuple[float, float, float, float]:
    """(x0, top, x1, bottom) em coordenadas do pdfplumber, na proporcao 1200x630."""
    px0, ptop, px1, pbottom = pagina.bbox
    larg_pag, alt_pag = px1 - px0, pbottom - ptop

    for padrao in _padroes(titulo):
        try:
            achados = pagina.search(padrao, case=False)
        except Exception:  # noqa: BLE001 - regex ou pagina sem texto: tenta o proximo
            achados = []
        if achados:
            achado = achados[0]
            larg = larg_pag * FRACAO_LARGURA
            alt = larg * ALTURA / LARGURA
            centro = (achado["x0"] + achado["x1"]) / 2
            x0 = min(max(centro - larg / 2, px0), px1 - larg)
            top = min(max(achado["top"] - alt * MARGEM_ACIMA, ptop), max(pbottom - alt, ptop))
            return (x0, top, x0 + larg, min(top + alt, pbottom))

    alt = min(larg_pag * ALTURA / LARGURA, alt_pag)
    return (px0, ptop, px1, ptop + alt)


def gerar_previa(pdf_path: str | Path, titulo: str, destino: Path) -> Path:
    """Renderiza o recorte da 1a pagina do PDF e grava o JPEG em `destino`."""
    import pdfplumber
    from PIL import Image

    with pdfplumber.open(str(pdf_path)) as pdf:
        pagina = pdf.pages[0]
        recorte = pagina.crop(caixa_do_recorte(pagina, titulo), strict=False)
        imagem = recorte.to_image(width=LARGURA, antialias=True).original.convert("RGB")

    if imagem.width != LARGURA:
        imagem = imagem.resize((LARGURA, max(1, round(imagem.height * LARGURA / imagem.width))))
    # Fundo branco: se o recorte ficar mais baixo que 630 (pagina "deitada"), nao distorce.
    tela = Image.new("RGB", (LARGURA, ALTURA), "white")
    tela.paste(imagem.crop((0, 0, LARGURA, min(ALTURA, imagem.height))), (0, 0))

    # Grava num temporario e troca de nome: dois pedidos ao mesmo tempo nunca servem um
    # JPEG pela metade.
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destino.parent, suffix=".jpg", delete=False) as tmp:
        tela.save(tmp, "JPEG", quality=82, optimize=True, progressive=True)
    Path(tmp.name).replace(destino)
    return destino
