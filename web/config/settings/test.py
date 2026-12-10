"""Configuracoes dos testes automatizados.

Uso (a partir de web/):
    python manage.py test --settings=config.settings.test

Herda o dev.py (SQLite; o Django cria e apaga um banco de teste separado) e garante que
nenhum teste saia para a rede nem gere custo: cotacao do dolar fixa, delimitador
desligado e um executor que bloqueia conexoes externas (config.test_runner).
"""
from .dev import *  # noqa: F401,F403

COTACAO_USD_BRL = "5.00"          # sem consulta a PTAX do Banco Central
DELIMITADOR_BASE_URL = ""         # sem chamadas ao LLM local
DELIMITADOR_API_KEY = ""
SITE_URL = ""                     # URLs publicas montadas pela requisicao de teste

# Hash de senha rapido: so para os testes (o padrao PBKDF2 deixa a suite lenta).
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

TEST_RUNNER = "config.test_runner.SemRedeTestRunner"

# Nos testes, o console so mostra ERROR ou mais grave: os avisos esperados (404 de testes,
# novas tentativas do classificador) somem; erros de verdade continuam aparecendo. Os testes
# que conferem logs (assertLogs) capturam os registros por conta propria.
LOGGING = {**LOGGING, "handlers": {"console": {**LOGGING["handlers"]["console"], "level": "ERROR"}}}  # noqa: F405
