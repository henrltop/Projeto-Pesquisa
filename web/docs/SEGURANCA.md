# Verificação de segurança e boas práticas do LEX

**Data:** 09/12/2026.

**Escopo:** o código deste repositório e os arquivos de implantação (`web/deploy/`). A configuração real do servidor de produção (`.env`, serviços, proxy do IFMT) não foi inspecionada; as ações que dependem dela estão listadas no fim.

## Método

| Frente | Como foi feita |
|---|---|
| Dependências | Consulta à base pública de vulnerabilidades [OSV](https://osv.dev) com as versões fixadas em `requirements.txt`. Para incluir as dependências indiretas, rode o `pip-audit` (seção "Como repetir"). |
| Configuração do Django | Leitura de `config/settings/` e `manage.py check --deploy` com as configurações de produção. |
| Revisão do código | Autenticação das views, escape nos templates, SQL, CSRF, segredos no código, recursos externos, verificação de SSL e configuração do nginx. |

## Corrigido nesta verificação

| # | Achado | Gravidade | Correção |
|---|---|---|---|
| 1 | Chave de API do delimitador e endereço do servidor interno como valores padrão no código (`config/settings/base.py`) | Alta | Removidos. Agora vêm só de variáveis de ambiente (`DELIMITADOR_BASE_URL`, `DELIMITADOR_API_KEY`); a chave é opcional para Ollama local. |
| 2 | Dump versionado com dados pessoais: hashes de senha, e-mails, nomes, chaves de API cifradas, endereços internos do OpenWebUI e um nome de pessoa usado como termo de busca | Alta | `dados_exportados/dump_completo.json` anonimizado. Os usuários viraram `usuario1` … `usuario7` (inativos, sem senha utilizável); perfis sem chave e sem endereço. Classificações, revisões e etapas não mudaram. |
| 3 | Django 5.1.15, série sem suporte. 8 vulnerabilidades corrigidas só nas séries 5.2 e 6.0: GHSA-wvqv-fj8w-qmhm (alta), GHSA-8qcx-xf44-272x, GHSA-crhf-3pfg-w68w, GHSA-q238-5cxm-5c9h (moderadas), GHSA-3h9f-r86x-qvjx, GHSA-8cjm-8mp7-r2xf, GHSA-923m-gv2p-w5qp, GHSA-h7pc-vwp9-298g (baixas) | Alta | Django 5.2.17 (LTS) |
| 4 | cryptography 46.0.7, usado para cifrar as chaves de API: GHSA-537c-gmf6-5ccf (OpenSSL embutido), GHSA-g6cj-pr64-35w5, GHSA-jwv3-5hgf-82ww, GHSA-m2h6-j472-rp4c | Alta | 50.0.0 |
| 5 | urllib3 2.6.3: GHSA-8988-9cw3-xx77, GHSA-mf9v-mfxr-j63j, GHSA-qccp-gfcp-xxvc, GHSA-vxq7-64xx-v4gw (altas), GHSA-gh4c-6fx4-qh6g | Alta | 2.8.0 |
| 6 | requests 2.32.3: GHSA-9hjg-9r4m-mvj7 (vazamento do `.netrc`), GHSA-gc5v-m9x4-r6x2 | Moderada | 2.33.0 |
| 7 | Tailwind carregado de CDN sem versão fixa, em todas as páginas (inclusive o login). O próprio Tailwind não recomenda esse CDN em produção. | Moderada | CSS gerado uma vez com o Tailwind 3.4.17, a mesma versão do CDN, e servido pelo LEX (`static/css/tailwind.css`; como gerar de novo: `tailwind.config.js`) |
| 8 | HTMX carregado do unpkg | Baixa | Arquivo local `static/js/htmx.min.js` (1.9.12). Conferido contra o registro do npm; SRI `sha384-ujb1lZYygJmzgSwoxRggbCHcjc0rB2XoQrxeTUQyRjrOnlCoYta87iKBWq3EsdM2`. |
| 9 | `STATICFILES_STORAGE`, removido no Django 5.1, era ignorado: a produção não comprimia os estáticos nem usava nomes com hash | Baixa | `STORAGES` com `CompressedManifestStaticFilesStorage` (whitenoise) |
| 10 | Verificação de SSL desligada no código nas chamadas ao OpenWebUI | Baixa | Configurável por `OPENWEBUI_VERIFY_SSL`. O padrão continua desligado (ver os riscos aceitos). |
| 11 | nginx expunha a versão nos cabeçalhos | Baixa | `server_tokens off;` em `deploy/nginx.conf` |
| 12 | Runbook com endpoint do delimitador incompatível com o Ollama local (`/ollama/api/chat` × `/api/chat`), o que faria o delimitador falhar sem erro visível | Média (funcional) | `deploy/README.md` e `.env.example` documentam `DELIMITADOR_ENDPOINT` para cada caso |

## Verificado e sem problema

- `DEBUG` desligado em produção. `DJANGO_SECRET_KEY`, `FIELD_ENCRYPTION_KEY` e `DJANGO_ALLOWED_HOSTS` são obrigatórios (`config/settings/prod.py`).
- Cookies de sessão e CSRF só por HTTPS, HSTS de 30 dias, `nosniff`, `X-Frame-Options: DENY` e `SECURE_PROXY_SSL_HEADER` coerente com o proxy.
- CSRF em todos os formulários e nas requisições HTMX (`static/js/iomat.js`, cabeçalho `X-CSRFToken`).
- Escape automático nos templates. O único `mark_safe` é o SVG do QR Code, gerado pelo próprio sistema a partir da URL pública.
- Nenhum SQL bruto (`raw`, `extra`, `cursor`).
- Só as views públicas previstas dispensam login: a home pública, a página pública do documento e os PDFs. A página e os PDFs só liberam documentos validados e as páginas do próprio ato.
- Validadores de senha do Django ativos.
- `.env` fora do controle de versão. As chaves de API dos usuários são cifradas (Fernet).

## Riscos aceitos e recomendações

| # | Situação | Decisão |
|---|---|---|
| R1 | O histórico do git ainda contém a chave antiga e o dump original | Recomendação. Apagar exige reescrever o histórico do repositório compartilhado, em comum acordo com a equipe. A troca da chave (ver as ações abaixo) elimina o risco principal. |
| R2 | Verificação de SSL desligada para o OpenWebUI e o delimitador, porque o certificado do servidor institucional é inválido | Aceito temporariamente. Ligar `OPENWEBUI_VERIFY_SSL=True` e `DELIMITADOR_VERIFY_SSL=True` quando o certificado for corrigido. |
| R3 | Login sem limite de tentativas | Recomendação: `limit_req` no nginx ou o pacote django-axes |
| R4 | Sem perfis de acesso: todo usuário logado pode buscar, revisar e editar | Aceito para a equipe pequena do projeto |
| R5 | O endereço do OpenWebUI é definido pelo usuário no perfil e o servidor faz requisições a ele (risco de SSRF) | Recomendação: lista de endereços permitidos. Exige login. |
| R6 | `config/settings/dev.py` tem uma chave Fernet fixa de desenvolvimento | Aceito. Vale só em desenvolvimento; a produção exige a variável. |
| R7 | O nginx serve `/media/` (PDFs) sem controle de acesso | Aceito. São páginas públicas do Diário Oficial, e o proxy do IFMT não encaminha `/media`. |
| R8 | Sem Content-Security-Policy | Recomendação futura. Exige reescrever os scripts e estilos inline. |
| R9 | Google Fonts: o IP de cada visitante, inclusive da página pública, vai para o Google | Recomendação: hospedar as fontes (Inter e JetBrains Mono, licença OFL) no próprio LEX |
| R10 | Cadeia do certificado HTTPS incompleta no proxy do IFMT (falta o intermediário da RNP): o navegador contorna, mas robôs de prévia de link e clientes HTTP recusam | Encaminhar à TI do IFMT |

### Avisos esperados do `check --deploy` que não se aplicam

Confirmado em 09/12/2026, com o Django 5.2.17: `check` sem problemas; `check --deploy` com apenas os dois avisos abaixo.

- **`security.W008` (`SECURE_SSL_REDIRECT`):** o nginx sempre envia `X-Forwarded-Proto: https` ao Django, e o redirecionamento de HTTP para HTTPS é feito no proxy do IFMT.
- **`security.W021` (`SECURE_HSTS_PRELOAD`):** a lista de preload valeria para o domínio inteiro do IFMT, o que não cabe a um sistema isolado.

## Ações fora do código

1. Gerar uma nova chave no OpenWebUI para o delimitador, desativar a antiga e colocá-la em `DELIMITADOR_API_KEY` no `.env` de produção.
2. Quem tinha conta no dump antigo deve trocar a senha, se ainda usar a mesma.
3. No `.env` de produção: com Ollama local, `DELIMITADOR_BASE_URL=http://localhost:11434` e `DELIMITADOR_ENDPOINT=/api/chat`. Com OpenWebUI, endereço, chave e `/ollama/api/chat`.
4. No arquivo do nginx do servidor, acrescentar `server_tokens off;` logo abaixo de `server_name` e recarregar (`sudo nginx -t && sudo systemctl reload nginx`). Não copie o `deploy/nginx.conf` por cima: ele traz o domínio genérico `SEU_DOMINIO`.
5. Pedir à TI do IFMT a correção da cadeia do certificado (R10).

## Como repetir a verificação

A partir de `web/`, com o ambiente virtual ativo:

```bash
pip install pip-audit && pip-audit -r requirements.txt   # vulnerabilidades, inclusive dependências indiretas

DJANGO_SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(50))") \
FIELD_ENCRYPTION_KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())") \
DJANGO_ALLOWED_HOSTS=exemplo.edu.br \
python manage.py check --deploy --settings=config.settings.prod

python manage.py test --settings=config.settings.test   # suite automatizada (sem rede, sem custo)
```
