"""Desenvolvimento local apontando para o PostgreSQL (clone do servidor).

O dev.py sobrescreve DATABASES para SQLite; este modulo herda o base.py, que le
as variaveis POSTGRES_* do .env, e mantem DEBUG ligado. Use assim:

    set DJANGO_SETTINGS_MODULE=config.settings.local_pg
    python manage.py runserver
"""
from .base import *  # noqa: F401,F403

DEBUG = True

ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# Armazenamento simples de estaticos (sem manifest: nao exige collectstatic).
STORAGES = {
    **STORAGES,  # noqa: F405
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
