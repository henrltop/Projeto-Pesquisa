# Deploy — IOMAT Mineração

Runbook para subir o sistema em um servidor **Ubuntu 24.04** próprio (ex.: a
máquina da faculdade com a GPU/Ollama), **exposto na internet com HTTPS**, modo
**nativo** (systemd + Gunicorn + Nginx). Banco **PostgreSQL** (obrigatório — a
busca full-text não funciona em SQLite).

## Arquivos desta pasta

| Arquivo | Para quê |
|---|---|
| `gunicorn-iomat.service` | unit systemd do Gunicorn (Django/WSGI) |
| `celery-iomat.service` | unit systemd do worker Celery (classificação) |
| `nginx.conf` | server block do Nginx (proxy reverso) |
| `deploy.sh` | script de atualização (`git pull` + migrate + restart) |
| `ver_gastos.sh` | mostra o gasto estimado com IA (mesmos números do painel, em US$ e R$) |

---

## 1. Pacotes do sistema

```bash
sudo apt update && sudo apt install -y \
    python3-venv python3-dev build-essential libpq-dev \
    postgresql postgresql-contrib redis-server nginx git certbot python3-certbot-nginx
```

> O Ollama já está instalado nesta máquina; nada a fazer quanto a ele aqui.

## 2. Usuário de sistema + código

```bash
sudo useradd --system --home-dir /srv/iomat --shell /bin/bash iomat
sudo install -d -o iomat -g iomat /srv/iomat
sudo -u iomat git clone https://github.com/henrltop/Projeto-Pesquisa.git /srv/iomat
```

## 3. PostgreSQL

```bash
sudo -u postgres psql -c "CREATE USER iomat WITH PASSWORD 'TROQUE_ISTO';"
sudo -u postgres psql -c "CREATE DATABASE iomat OWNER iomat;"
```

## 4. Ambiente virtual + dependências (como o usuário iomat)

```bash
sudo -u iomat bash
cd /srv/iomat/web
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

## 5. Configuração (`.env`)

```bash
cp .env.example .env
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # FIELD_ENCRYPTION_KEY
python -c "import secrets; print(secrets.token_urlsafe(50))"                                 # DJANGO_SECRET_KEY
nano .env
```

Conteúdo mínimo do `.env` em produção:

```ini
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=<token gerado>
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=seudominio.edu.br
POSTGRES_PASSWORD=<a senha do passo 3>
FIELD_ENCRYPTION_KEY=<a chave Fernet gerada>
REDIS_URL=redis://localhost:6379/0
# Delimitador de atos. Use UMA das opções (sem DELIMITADOR_BASE_URL ele fica
# desligado e a classificação usa a página isolada):
# (a) Ollama na própria máquina, sem chave:
DELIMITADOR_BASE_URL=http://localhost:11434
DELIMITADOR_ENDPOINT=/api/chat
# (b) via OpenWebUI, com chave:
# DELIMITADOR_BASE_URL=https://<servidor-openwebui>
# DELIMITADOR_API_KEY=<chave do OpenWebUI>
# DELIMITADOR_ENDPOINT=/ollama/api/chat
DJANGO_SITE_URL=https://seudominio.edu.br   # link da citação, do QR Code e das fichas
# Opcionais:
# OPENWEBUI_VERIFY_SSL=True    # quando o certificado do OpenWebUI for válido
# COTACAO_USD_BRL=5.68         # valor fixo do dólar no painel (padrão: PTAX automática)
```

> A lista completa de variáveis, com o padrão de cada uma, está em
> [`../README.md`](../README.md#configuração-env).

> O `DELIMITADOR_ENDPOINT` precisa combinar com o servidor: o Ollama direto
> responde em `/api/chat`; `/ollama/api/chat` é o caminho do OpenWebUI. Com o
> endpoint errado, toda chamada falha e o LEX cai, sem erro visível, para a
> classificação da página isolada.

> `DJANGO_SETTINGS_MODULE=config.settings.prod` é **obrigatório no `.env`**: o
> `config/celery.py` cai em `dev` (SQLite) se essa variável não estiver no
> ambiente do worker.

## 6. Migrar + estáticos + superusuário (banco limpo)

```bash
# manage.py usa settings.dev por padrao; force prod nesta shell:
export DJANGO_SETTINGS_MODULE=config.settings.prod
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser
exit   # sai do shell do usuario iomat
```

## 7. Serviços systemd (Gunicorn + Celery)

```bash
sudo cp /srv/iomat/web/deploy/gunicorn-iomat.service /etc/systemd/system/
sudo cp /srv/iomat/web/deploy/celery-iomat.service  /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now gunicorn-iomat celery-iomat
systemctl status gunicorn-iomat celery-iomat   # devem estar "active (running)"
```

## 8. Nginx

```bash
sudo cp /srv/iomat/web/deploy/nginx.conf /etc/nginx/sites-available/iomat
sudo nano /etc/nginx/sites-available/iomat        # troque SEU_DOMINIO
sudo ln -s /etc/nginx/sites-available/iomat /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

## 9. HTTPS

**Se a faculdade termina o TLS num proxy central** (caso do IFMT): **não rode
certbot aqui**. O `nginx.conf` já envia `X-Forwarded-Proto: https`, então o
Django trata a requisição como segura. Peça à TI:

> encaminhar `seudominio` → `http://<IP-deste-servidor>:80`, preservando o
> header `Host` e enviando `X-Forwarded-Proto: https`.

Se um dia o servidor tiver IP público direto (sem proxy), aí sim:
`sudo certbot --nginx -d seudominio` (e o certbot cuida do bloco 443).

## 10. Firewall (se houver ufw)

```bash
sudo ufw allow 'Nginx Full'   # libera 80 e 443
sudo ufw allow OpenSSH
```

---

## Comandos rápidos: `reiniciar_sistema` e `atualizar_sistema`

Três comandos globais para operar o site sem decorar caminhos:

- **`reiniciar_sistema`** — reinicia o site (Gunicorn + Celery).
- **`atualizar_sistema`** — `git pull` + dependências + migrações + estáticos + restart.
- **`ver_gastos`** — mostra o gasto estimado com IA (classificação + metadados, por
  modelo e por mês), com os mesmos números da seção "Gastos com IA" do painel, em US$ e R$.

### Instalação (uma vez só)

Rode no servidor, com sudo. Cria "atalhos" em `/usr/local/bin` apontando para os
scripts do repositório (assim `atualizar_sistema` também mantém a si mesmo atualizado):

```bash
cd /srv/iomat && sudo -u iomat git pull --ff-only          # traz os scripts
sudo chmod +x /srv/iomat/web/deploy/reiniciar_sistema.sh \
              /srv/iomat/web/deploy/atualizar_sistema.sh \
              /srv/iomat/web/deploy/ver_gastos.sh
sudo ln -sf /srv/iomat/web/deploy/reiniciar_sistema.sh /usr/local/bin/reiniciar_sistema
sudo ln -sf /srv/iomat/web/deploy/atualizar_sistema.sh /usr/local/bin/atualizar_sistema
sudo ln -sf /srv/iomat/web/deploy/ver_gastos.sh /usr/local/bin/ver_gastos
```

### Uso (do dia a dia)

```bash
reiniciar_sistema     # reinicia o site
atualizar_sistema     # puxa do git e sobe a nova versão
ver_gastos            # gasto estimado com IA (mesmos números do painel)
```

> Os dois usam `sudo` internamente (reiniciar serviços / rodar como usuário
> `iomat`). Rode-os com um usuário que tenha sudo. Para não pedir senha toda vez,
> dá para liberar no sudoers só o necessário (opcional).

> **Antes de rodar o `atualizar_sistema`**, rode os testes na sua máquina, na versão que vai
> subir: `python manage.py test --settings=config.settings.test` (ver
> [`../README.md`](../README.md#testes)). Eles não acessam a rede nem geram custo.

### Alternativa manual (equivalente ao `atualizar_sistema`)

```bash
sudo -u iomat bash /srv/iomat/web/deploy/deploy.sh
```

## Pegadinhas / observações

- **GPU única**: o worker Celery roda com `--concurrency=1` (classificação é
  sequencial; evita disputa de VRAM).
- **Limite de 4 h do Celery**: `CELERY_TASK_TIME_LIMIT` no `base.py` é 4 h, mas
  buscas com modelos de raciocínio (gpt-oss) chegaram a **4h25**. Se for usar
  modelos lentos, aumente o limite no `base.py` (ou via `--time-limit` no unit).
- **Logs**: `journalctl -u gunicorn-iomat -f` e `journalctl -u celery-iomat -f`.
- **Modelos por usuário**: o classificador (modelo, base_url, chave) é
  configurado no **Perfil/Admin** do app, não no `.env`. Para apontar o
  classificador ao Ollama local, use a base URL local no perfil.
- **Trazer dados depois**: para carregar o dump do experimento,
  `python manage.py loaddata dados_exportados/dump_completo.json`. Os usuários
  desse dump são **anonimizados** (`usuario1` … `usuario7`, inativos, sem senha
  utilizável, sem e-mail e sem chave de API): servem só para manter as revisões
  ligadas a um revisor. Para entrar no sistema, crie um usuário próprio.
