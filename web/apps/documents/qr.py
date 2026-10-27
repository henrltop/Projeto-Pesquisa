"""QR Code da URL publica de um documento (pagina publica e fichas DOCX).

Sempre preto sobre fundo branco, inclusive no tema escuro: QR invertido (claro sobre
escuro) falha em muitos leitores de celular. Borda de 4 modulos (zona de silencio
exigida pela norma do QR Code) ja embutida na imagem.
"""
from io import BytesIO

import segno


def _qr(url: str):
    return segno.make(url, micro=False, error="m")


def qr_svg(url: str) -> str:
    """SVG inline, sem largura/altura fixas (o tamanho vem do CSS de quem usa)."""
    return _qr(url).svg_inline(scale=1, border=4, omitsize=True, dark="#000", light="#fff")


def qr_png(url: str) -> bytes:
    """PNG para embutir no DOCX (10 px por modulo: nitido mesmo impresso pequeno)."""
    buffer = BytesIO()
    _qr(url).save(buffer, kind="png", scale=10, border=4, dark="#000", light="#fff")
    return buffer.getvalue()
