# LEX — sistema web (Django)

Sistema de triagem de documentos do Diário Oficial de Mato Grosso (IOMAT) assistida por IA, com revisão humana. Ele busca páginas na API pública do IOMAT, classifica a relevância de cada uma com um modelo de linguagem, passa tudo por revisão humana e entrega os documentos aprovados como planilha, fichas para o livro e páginas públicas citáveis.

Este é o sistema em uso. O protótipo em Streamlit (`../app_iomat.py`) é de março de 2026 e fica no repositório só como histórico.

## O que o sistema faz

**1. Busca.** Em `/buscas/nova/`, o pesquisador informa o termo, os anos e a busca exata. A busca roda em segundo plano (Celery), em 6 etapas que aparecem com o progresso em `/buscas/<id>/`:

| Etapa | O que faz |
|---|---|
| Extração | Consulta a API do IOMAT ano a ano, página por página de resultados. |
| Deduplicação | Cada página do Diário é um documento único (edição + página). Documento já revisado é reaproveitado, a menos que a opção "Forçar reclassificação" (modo benchmark) esteja marcada. |
| Classificação | O modelo atribui uma de 4 categorias: **super relevante**, **relevante**, **duvidoso** ou **irrelevante**. Respostas fora do formato viram a classe técnica **erro**. Com o delimitador ligado, um modelo local identifica antes as páginas vizinhas que pertencem ao mesmo ato. |
| Download | Baixa o PDF da página para super relevante, relevante e duvidoso. As demais páginas são baixadas sob demanda, quando alguém as abre. |
| Indexação | Vetor de busca em português (só no PostgreSQL). |
| Revisão | Os duvidosos entram na fila de revisão humana. |

**2. Revisão humana.**
- A fila fica em `/revisao/`. Qualquer documento pode ser validado também pela lista de documentos, no link "validar".
- As decisões possíveis são super relevante, aprovado, aprovado com ressalva e rejeitado.
- A justificativa é obrigatória quando a decisão discorda da IA.
- Cada documento tem uma única revisão: uma nova decisão substitui a anterior.

**3. Metadados.** Ao aprovar um documento, a IA extrai 11 campos bibliográficos: tipo, número, data, ente emissor, ementa, resumo etc. O pesquisador pode editá-los, e a edição recebe a marcação "editado manualmente".

**4. Entrega dos resultados:**
- **Exportação** (`/documentos/exportar/`): de uma ou várias buscas, gera uma planilha CSV com 14 colunas e fichas DOCX, uma por página, com citação ABNT e QR Code.
- **Página pública** (`/documentos/<id>/`, sem login): existe para documentos aprovados que já têm metadados. Mostra o PDF só das páginas do ato, a citação ABNT, o QR Code e a prévia de link (meta tags), cuja imagem é um recorte da própria página do ato.
- **Linha do tempo** (seção da página inicial `/`, sem login): reúne os atos que têm página pública em ordem cronológica, com filtros por década, tipo de ato e palavra, um mini-gráfico de atos por ano e os marcos da legislação educacional nacional como referência.

**5. Avaliação cega** (`/validacao/`, acessível só pela URL). Monta uma amostra estratificada de documentos já classificados. O pesquisador decide sem ver a classificação da IA, que só aparece depois do voto, e o sistema calcula a concordância.

**6. Painel** (`/app/`). Mostra indicadores, mapa de calor por tipo e ano, gastos com IA (em US$ e R$) e gráficos de concordância IA × humano.

## Tecnologias

| Camada | Tecnologia |
|---|---|
| Aplicação | Python 3.12 ou 3.13, Django 5.2 (LTS) |
| Interface | Templates do Django + HTMX 1.9.12 + Tailwind 3.4.17, servidos pelo próprio LEX, sem CDN |
| Tarefas em segundo plano | Celery 5.4 + Redis |
| Banco | PostgreSQL em produção; SQLite em desenvolvimento e testes |
| IA | SDK da OpenAI (OpenAI ou servidor OpenWebUI); delimitador via Ollama |
| Documentos | pdfplumber (texto dos PDFs), python-docx (fichas), segno (QR Code) |
| Produção | Gunicorn + Nginx + systemd; WhiteNoise para os estáticos |

As versões exatas estão em `requirements.txt`.

## Estrutura do código

```
web/
  config/                 settings (base, dev, prod, local_pg, test), urls, celery, test_runner
  apps/
    core/                 nucleo do pipeline
      tasks.py            a busca completa (as 6 etapas)
      iomat_client.py     API do IOMAT (busca paginada e PDFs)
      openai_client.py    classificador e extrator de metadados (os prompts estao aqui)
      delimitador.py      delimitador de atos multipagina (LLM local)
      contexto.py         monta o texto das paginas do ato para o classificador
      pdf_text.py         texto OCR de uma pagina do PDF
      precos.py           custo por modelo e resumo de gastos (painel e analise_gastos)
      cambio.py           cotacao do dolar (PTAX) para os valores em reais
      links.py            URLs publicas absolutas
      dispatcher.py       envia a busca ao Celery ou a uma thread local
      providers.py        lista os modelos disponiveis no provedor do usuario
      management/         comandos de gerenciamento (ver abaixo)
    accounts/             login, perfil, provedor/modelo de IA, chave de API cifrada
    searches/             buscas (SearchJob) e suas etapas
    documents/            documentos, classificacoes, metadados, pagina publica, exportacao
                          (fichas.py = DOCX, qr.py = QR Code, queries.py = consultas)
    reviews/              revisao humana e fila de pendentes
    validations/          avaliacao cega (sampling.py = amostra estratificada)
    dashboard/            painel (concordancia.py = graficos IA x humano)
    public/               home publica
  templates/              HTML (Django + HTMX)
  static/                 app.css, tailwind.css (gerado), iomat.js, htmx.min.js, imagens
  deploy/                 systemd, nginx e scripts de operacao (ver deploy/README.md)
  docs/                   experimento com modelos locais e verificacao de seguranca
  dados_exportados/       dump anonimizado do experimento de junho de 2026
  tailwind.config.js      configuracao para gerar static/css/tailwind.css
```

## Como rodar localmente

Linux, a partir desta pasta (`web/`):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # os padroes de desenvolvimento ja funcionam
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Acesse `http://localhost:8000` (página pública) ou `http://localhost:8000/app/` (painel, após o login). No perfil (`/contas/perfil/`), configure o provedor de IA e a chave antes de criar uma busca.

> **Windows:** ative o ambiente com `.venv\Scripts\activate` e copie o arquivo com `copy .env.example .env`. O resto é igual.

**Execução das buscas em desenvolvimento:**
- **Sem Redis (padrão):** se `REDIS_URL` não estiver definido, a busca roda numa thread do próprio `runserver` (`CELERY_EAGER=1`). Não precisa de worker.
- **Com Redis e worker, como em produção:**
  ```bash
  docker compose -f docker-compose.dev.yml up -d redis   # e REDIS_URL=redis://localhost:6379/0 no .env
  celery -A config worker -l info --concurrency=1        # outro terminal
  python manage.py runserver
  ```

**Com PostgreSQL local:** rode `docker compose -f docker-compose.dev.yml up -d postgres` e use `DJANGO_SETTINGS_MODULE=config.settings.local_pg`.

## Configuração (`.env`)

O `.env` é lido em `config/settings/base.py`. O modelo é o `.env.example`. **Nunca versione o `.env`.**

| Variável | Padrão | Para que serve |
|---|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.dev` | `dev`, `prod`, `local_pg` ou `test` |
| `DJANGO_SECRET_KEY` | inseguro (só dev) | Obrigatória em produção |
| `DJANGO_ALLOWED_HOSTS` | vazio | Domínios aceitos. Obrigatória em produção. |
| `DEBUG` | `True` | Só em dev. Em produção o DEBUG é sempre desligado. |
| `DJANGO_SITE_URL` | vazio | Domínio público usado na citação ABNT, no QR Code, nas fichas e nas meta tags. Vazio = domínio da requisição. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | `iomat`, `iomat`, —, `localhost`, `5432` | Banco em produção e em `local_pg` |
| `REDIS_URL` | `redis://localhost:6379/0` | Broker do Celery. Em dev, sem ela, a busca roda em thread. |
| `FIELD_ENCRYPTION_KEY` | — | Cifra as chaves de API dos usuários. Obrigatória em produção; o dev tem uma chave fixa de reserva. Gere com `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. |
| `DELIMITADOR_BASE_URL` | vazio (desligado) | Endereço do OpenWebUI ou do Ollama local (`http://localhost:11434`). Vazio = classificação pela página isolada. |
| `DELIMITADOR_API_KEY` | vazio | Chave do OpenWebUI (o Ollama local não usa) |
| `DELIMITADOR_ENDPOINT` | `/ollama/api/chat` | `/ollama/api/chat` via OpenWebUI; `/api/chat` no Ollama direto |
| `DELIMITADOR_MODELO`, `DELIMITADOR_NUM_CTX`, `DELIMITADOR_JANELA`, `DELIMITADOR_TRECHO` | `gpt-oss:20b`, `8192`, `2`, `2500` | Modelo, janela de contexto, páginas vizinhas de cada lado e caracteres por página enviados ao delimitador |
| `DELIMITADOR_VERIFY_SSL`, `OPENWEBUI_VERIFY_SSL` | `False` | Verificação do certificado nas chamadas ao delimitador e ao OpenWebUI. Ligue quando o certificado do servidor for válido. |
| `COTACAO_USD_BRL` | vazio (PTAX automática) | Cotação fixa do dólar para os valores em reais (ex.: `5.68`) |

## Modelos de IA e custos

**Classificador e extrator de metadados.** Cada usuário escolhe o provedor no perfil:
- **OpenAI:** usa a chave do usuário e o modelo padrão do sistema, `MODELO_OPENAI_PADRAO` em `apps/accounts/models.py` (hoje `gpt-6-luna`).
- **OpenWebUI:** usa endereço, chave e um modelo escolhido na lista do servidor.

**Delimitador.** É configurado pelo `.env` (veja acima) e é independente do provedor do usuário.

**Custo:**
- **Onde fica a tabela:** os preços estão em `OPENAI_PRECOS_POR_MODELO`, em `config/settings/base.py`, em US$ por milhão de tokens.
- **Como é calculado:** cada registro usa o preço do modelo que o gerou, então trocar de modelo não reprecifica o histórico.
- **Modelo fora da tabela:** um modelo local ou institucional aparece como **"sem custo"**.
- **Onde aparece:** o painel e o comando `analise_gastos` usam a mesma função (`resumo_gastos` em `apps/core/precos.py`) e mostram os mesmos números.
- **Valores em reais:** usam a PTAX do Banco Central (cache de 12 h) ou o `COTACAO_USD_BRL`.

**Para trocar o modelo padrão da OpenAI:**
1. Acrescente o preço dele em `OPENAI_PRECOS_POR_MODELO`. Sem isso, as buscas ficam "sem custo" e o log avisa.
2. Mude `MODELO_OPENAI_PADRAO`.

**Prompts.** Ficam em `apps/core/openai_client.py` (`PROMPT_SISTEMA` e `PROMPT_SISTEMA_METADADOS`) e em `apps/core/delimitador.py`. O prompt do classificador é o mesmo usado no experimento de junho de 2026: alterá-lo muda a comparabilidade com esses resultados.

## Testes

```bash
python manage.py test --settings=config.settings.test
```

- **Escopo:** são 106 testes, que cobrem classificador, delimitador, pipeline de busca, paginação do IOMAT, custos, página pública, linha do tempo, citação, exportação, revisão e avaliação cega. Rodam em segundos.
- **Banco:** um SQLite de teste, criado e apagado a cada execução.
- **Sem rede e sem custo:** as chamadas externas são simuladas. O executor (`config/test_runner.py`) **bloqueia qualquer acesso à rede**, então um teste que tente chamar a OpenAI, o IOMAT ou o Banco Central falha na hora, sem gastar crédito.
- **Testes novos:** vão em `apps/<app>/tests/test_*.py`. As fábricas de dados ficam em `apps/core/tests/fabricas.py`.

## Comandos de gerenciamento

| Comando | O que faz |
|---|---|
| `python manage.py analise_gastos` | Resumo de gastos com IA, com os mesmos números do painel, em US$ e R$. Em produção: `ver_gastos`. |
| `python manage.py exportar_respostas [--saida arquivo.csv]` | CSV com todas as classificações e a resposta bruta da IA (análise e benchmark) |
| `python manage.py limpar_pdfs_antigos [--dias 2] [--dry-run]` | Apaga PDFs baixados sob demanda que estão sem uso há N dias |
| `python manage.py reclassificar_com_contexto [--dry-run] [--limit N]` | Reclassifica documentos com contexto multipágina, mantendo as classificações antigas. **Chama a IA: gera custo.** Use `--dry-run` antes. |
| `python manage.py relatorio_contexto [--saida arquivo.csv]` | Comparativo da classificação sem contexto × com contexto × decisão humana |
| `python manage.py seed_demo` | Dados fictícios para demonstração, **só em desenvolvimento** |

> ⚠️ **`seed_demo` é só para um banco local vazio.** Ele cria usuários staff com senha conhecida, e o `--limpar` apaga **todas** as buscas, documentos, classificações e revisões, não só os dados de demonstração. Por isso o comando se recusa a rodar com o DEBUG desligado (produção).

## Arquivos estáticos

O HTMX (`static/js/htmx.min.js`) e o CSS do Tailwind (`static/css/tailwind.css`) são servidos pelo próprio LEX.

Se você usar classes novas do Tailwind nos templates, **gere o `tailwind.css` de novo**. Os comandos estão no topo de `tailwind.config.js`: baixar o programa oficial do Tailwind 3.4.17, conferir o hash e rodar com `--minify`.

Em produção, o `collectstatic` (feito pelo `atualizar_sistema`) gera os nomes com hash e os arquivos comprimidos.

## Documentação relacionada

- [`deploy/README.md`](deploy/README.md): implantação no servidor e comandos de operação (`atualizar_sistema`, `reiniciar_sistema`, `ver_gastos`).
- [`docs/SEGURANCA.md`](docs/SEGURANCA.md): verificação de segurança (dez/2026), riscos aceitos e como repetir.
- [`docs/README.md`](docs/README.md): experimento de junho de 2026 com modelos locais (métricas e gráficos).
