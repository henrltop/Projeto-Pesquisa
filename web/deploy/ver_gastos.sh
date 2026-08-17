#!/usr/bin/env bash
# ver_gastos — mostra o gasto estimado (USD) x buscas realizadas em producao.
# Instale como comando global (ver deploy/README.md) e rode: ver_gastos
set -euo pipefail

RAIZ="/srv/iomat"
APP="$RAIZ/web"

sudo -u iomat bash -c "cd '$APP' && . .venv/bin/activate && export DJANGO_SETTINGS_MODULE=config.settings.prod && python manage.py analise_gastos"
