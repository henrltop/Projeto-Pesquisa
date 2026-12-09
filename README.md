# LEX — triagem assistida por IA de documentos do Diário Oficial de Mato Grosso

> **Vínculo institucional:** desenvolvido para o projeto de pesquisa **"Mapeamento da legislação do ensino superior tecnológico (1961-2008)"**, do IFMT Campus Cuiabá.

O LEX busca páginas do Diário Oficial na API pública do IOMAT e classifica a relevância de cada uma com modelos de linguagem (OpenAI ou modelos locais via Ollama/OpenWebUI). Cada decisão passa por revisão humana. Os documentos aprovados viram planilha, fichas para o livro da pesquisa e páginas públicas citáveis, com citação ABNT e QR Code.

## Onde está cada coisa

| Caminho | O que é |
|---|---|
| [`web/`](web/) | **O sistema em uso** (Django). Comece por [`web/README.md`](web/README.md): funcionalidades, instalação, configuração e testes. |
| [`web/deploy/`](web/deploy/README.md) | Implantação no servidor e comandos de operação |
| [`web/docs/`](web/docs/) | Experimento com modelos locais (jun/2026) e [verificação de segurança](web/docs/SEGURANCA.md) (dez/2026) |
| `app_iomat.py`, `buscar_iomat.py`, `requirements.txt` (raiz) | Protótipo em Streamlit (mar/2026), mantido só como histórico. Não recebe mais atualizações. |

> O `requirements.txt` da raiz é o do protótipo. Para o sistema, use `web/requirements.txt`.

## Início rápido

```bash
cd web
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate && python manage.py createsuperuser
python manage.py runserver
```

Os detalhes estão em [`web/README.md`](web/README.md).

## Autores e desenvolvedores

* [Beatriz Schuindt](https://github.com/BeatrizSchuindt)
* [Henrique](https://github.com/henrltop)
