"""Classificador: leitura do JSON em 3 niveis e tratamento das respostas (Quadro 7)."""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from apps.core.openai_client import ClassificacaoParseError, OpenAIClassifier, OpenAIMetadataExtractor, extrair_json

JSON_OK = '{"classificacao": "relevante", "tipo_ato": "Portaria", "justificativa": "Trata de curso técnico."}'


def _resposta(conteudo: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=conteudo))],
        usage=SimpleNamespace(prompt_tokens=120, completion_tokens=30),
    )


class _ClienteFalso:
    """Imita client.chat.completions.create: devolve (ou levanta) os itens na ordem."""

    def __init__(self, *itens):
        self.itens = list(itens)
        self.chamadas: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.chamadas.append(kwargs)
        item = self.itens.pop(0)
        if isinstance(item, Exception):
            raise item
        return _resposta(item)


def _classificador(*itens, base_url=None):
    clf = OpenAIClassifier(api_key="sk-teste", model="gpt-6-luna", base_url=base_url)
    clf.client = _ClienteFalso(*itens)
    return clf


def _prompt(chamada: dict) -> str:
    return chamada["messages"][1]["content"]


class ExtrairJsonTests(SimpleTestCase):
    def test_json_direto(self):
        self.assertEqual(extrair_json(JSON_OK)["classificacao"], "relevante")

    def test_json_em_cerca_markdown(self):
        self.assertEqual(extrair_json(f"```json\n{JSON_OK}\n```")["tipo_ato"], "Portaria")

    def test_json_com_texto_em_volta(self):
        self.assertEqual(extrair_json(f"Segue a resposta: {JSON_OK} Obrigado.")["classificacao"], "relevante")

    def test_resposta_vazia_ou_sem_json(self):
        for texto in ("", "sem nenhum json aqui"):
            with self.subTest(texto=texto), self.assertRaises(ClassificacaoParseError):
                extrair_json(texto)


class ClassificadorTests(SimpleTestCase):
    def test_resposta_valida_com_parametros_da_openai(self):
        clf = _classificador(JSON_OK)
        c = clf.classificar("texto do ato", "formação profissional")
        self.assertEqual((c.classificacao, c.tipo_ato), ("relevante", "Portaria"))
        self.assertEqual((c.tokens_input, c.tokens_output), (120, 30))
        chamada = clf.client.chamadas[0]
        self.assertEqual(chamada["temperature"], 0.0)
        self.assertEqual(chamada["response_format"], {"type": "json_object"})
        self.assertIn("Palavra-chave: 'formação profissional'", _prompt(chamada))

    def test_openwebui_comeca_sem_response_format(self):
        clf = _classificador(JSON_OK, base_url="http://localhost:3000/api")
        clf.classificar("texto", "termo")
        self.assertNotIn("response_format", clf.client.chamadas[0])

    def test_prompt_multipagina(self):
        clf = _classificador(JSON_OK)
        clf.classificar("===== PAGINA 4 (PAGINA-ALVO) =====", "termo", multipagina=True)
        self.assertIn("Termo de busca que retornou a pagina-alvo: 'termo'", _prompt(clf.client.chamadas[0]))

    def test_sem_json_tenta_de_novo_com_reforco(self):
        clf = _classificador("não sei responder", JSON_OK)
        c = clf.classificar("texto", "termo")
        self.assertEqual(c.classificacao, "relevante")
        self.assertEqual(len(clf.client.chamadas), 2)
        self.assertIn("IMPORTANTE: responda APENAS o JSON", _prompt(clf.client.chamadas[1]))

    def test_categoria_invalida_tres_vezes_vira_erro(self):
        invalida = '{"classificacao": "talvez", "tipo_ato": "", "justificativa": ""}'
        clf = _classificador(invalida, invalida, invalida)
        with self.assertRaises(ClassificacaoParseError) as ctx:
            clf.classificar("texto", "termo")
        self.assertEqual(len(clf.client.chamadas), 3)  # 3 tentativas no total
        self.assertEqual(ctx.exception.resposta_crua, invalida)
        self.assertIn('chave "classificacao"', _prompt(clf.client.chamadas[2]))
        # os reforcos se acumulam: a terceira tentativa carrega os dois anteriores
        self.assertEqual(_prompt(clf.client.chamadas[2]).count("IMPORTANTE"), 2)

    @mock.patch("apps.core.openai_client.time.sleep")
    def test_limite_de_requisicoes_tenta_de_novo(self, sleep):
        clf = _classificador(RuntimeError("Error code: 429 - Rate limit reached"), JSON_OK)
        self.assertEqual(clf.classificar("texto", "termo").classificacao, "relevante")
        sleep.assert_called_once_with(3)

    def test_falha_de_infraestrutura_e_propagada(self):
        clf = _classificador(ConnectionError("conexão recusada"))
        with self.assertRaises(ConnectionError):
            clf.classificar("texto", "termo")
        self.assertEqual(len(clf.client.chamadas), 1)

    def test_modelo_que_recusa_temperature_mantem_o_modo_json(self):
        clf = _classificador(RuntimeError("Unsupported parameter: 'temperature'"), JSON_OK)
        self.assertEqual(clf.classificar("texto", "termo").classificacao, "relevante")
        self.assertIn("temperature", clf.client.chamadas[0])
        self.assertNotIn("temperature", clf.client.chamadas[1])
        self.assertEqual(clf.client.chamadas[1]["response_format"], {"type": "json_object"})

    def test_servidor_que_recusa_response_format_mantem_a_temperatura(self):
        erro = RuntimeError("Invalid parameter: 'response_format' of type 'json_object' is not supported")
        clf = _classificador(erro, JSON_OK)
        self.assertEqual(clf.classificar("texto", "termo").classificacao, "relevante")
        self.assertNotIn("response_format", clf.client.chamadas[1])
        self.assertEqual(clf.client.chamadas[1]["temperature"], 0.0)

    def test_corta_tipo_e_justificativa(self):
        longo = '{"classificacao": "irrelevante", "tipo_ato": "%s", "justificativa": "%s"}' % ("T" * 300, "J" * 3000)
        c = _classificador(longo).classificar("texto", "termo")
        self.assertEqual((len(c.tipo_ato), len(c.justificativa)), (120, 2000))


class ExtratorDeMetadadosTests(SimpleTestCase):
    def test_modelo_que_recusa_temperature_mantem_o_modo_json(self):
        meta = '{"tipo_ato": "Portaria", "esfera_legislativa": "Estadual", "ementa": "Dispõe sobre o curso."}'
        extrator = OpenAIMetadataExtractor(api_key="sk-teste", model="gpt-6-luna")
        extrator.client = _ClienteFalso(RuntimeError("Unsupported parameter: 'temperature'"), meta)
        m = extrator.extrair("Texto do ato")
        self.assertEqual((m.tipo_ato, m.esfera_legislativa, m.numero_identificacao), ("Portaria", "estadual", ""))
        self.assertNotIn("temperature", extrator.client.chamadas[1])
        self.assertEqual(extrator.client.chamadas[1]["response_format"], {"type": "json_object"})
