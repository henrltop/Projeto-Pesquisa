"""Delimitador de atos multipagina e montagem do texto enviado ao classificador."""
from unittest import mock

from django.test import SimpleTestCase

from apps.core import contexto
from apps.core.delimitador import Delimitador, _extrai_paginas, _trecho


class ExtraiPaginasTests(SimpleTestCase):
    def test_json_simples(self):
        self.assertEqual(_extrai_paginas('{"paginas":[3,4]}'), [3, 4])

    def test_ignora_raciocinio_e_cercas(self):
        resposta = '<think>talvez {"paginas":[1]}</think>\n```json\n{"paginas":[4,5]}\n```'
        self.assertEqual(_extrai_paginas(resposta), [4, 5])

    def test_usa_o_ultimo_objeto_valido(self):
        self.assertEqual(_extrai_paginas('{"paginas":[1]} depois {"paginas":[2,3]}'), [2, 3])

    def test_sem_json(self):
        self.assertIsNone(_extrai_paginas("não consegui"))


class TrechoTests(SimpleTestCase):
    def test_texto_curto_fica_inteiro_e_normalizado(self):
        self.assertEqual(_trecho("  a   b \n c ", 100), "a b c")

    def test_texto_longo_vira_inicio_e_fim(self):
        texto = "A" * 3000 + "Z" * 3000
        t = _trecho(texto, 2500)
        self.assertTrue(t.startswith("INICIO: " + "A" * 1250))
        self.assertTrue(t.endswith(" ... FIM: " + "Z" * 1250))


class DelimitadorTests(SimpleTestCase):
    def _delimitador(self, chave="chave"):
        return Delimitador("http://localhost:11434", chave, "gpt-oss:20b", endpoint="/api/chat")

    def test_configurado_exige_endereco_e_modelo_mas_nao_chave(self):
        self.assertFalse(Delimitador("", "", "gpt-oss:20b").configurado)
        self.assertTrue(Delimitador("http://localhost:11434", "", "gpt-oss:20b").configurado)

    def test_saneamento_so_paginas_oferecidas_e_alvo_garantido(self):
        d = self._delimitador()
        with mock.patch.object(d, "_chat", return_value='{"paginas":[1,5,9]}'):
            self.assertEqual(d.delimitar(4, {3: "a", 4: "b", 5: "c"}), [4, 5])

    def test_falha_na_chamada_devolve_none(self):
        d = self._delimitador()
        with mock.patch.object(d, "_chat", side_effect=RuntimeError("Delimitador falhou")), \
                self.assertLogs("apps.core.delimitador", level="ERROR"):
            self.assertIsNone(d.delimitar(4, {3: "a", 4: "b"}))

    def test_cabecalho_de_autenticacao_so_com_chave(self):
        resposta = mock.Mock(**{"json.return_value": {"message": {"content": '{"paginas":[4]}'}}})
        with mock.patch("apps.core.delimitador.requests.post", return_value=resposta) as post:
            self._delimitador(chave="").delimitar(4, {3: "a", 4: "b"})
            self.assertNotIn("Authorization", post.call_args.kwargs["headers"])
            self.assertEqual(post.call_args.args[0], "http://localhost:11434/api/chat")
            self.assertEqual(post.call_args.kwargs["json"]["options"]["num_ctx"], 8192)
            self._delimitador(chave="segredo").delimitar(4, {3: "a", 4: "b"})
            self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer segredo")


class _DelimitadorFalso:
    configurado = True

    def __init__(self, paginas=None, erro=None):
        self.paginas, self.erro = paginas, erro

    def delimitar(self, pagina_alvo, paginas_texto):
        if self.erro:
            raise self.erro
        return self.paginas


@mock.patch("apps.core.contexto.numpag_edicao", return_value=10)
@mock.patch("apps.core.contexto.texto_da_pagina", side_effect=lambda tipo, ed, p: f"[texto da página {p}] " * 800)
class MontarContextoTests(SimpleTestCase):
    def _montar(self, delimitador, texto_alvo="[texto da página alvo]"):
        return contexto.montar_contexto_delimitado(
            tipo_edicao=1, edicao_id="123", pagina=4, texto_alvo=texto_alvo,
            delimitador=delimitador, janela=2, cache={},
        )

    def test_intervalo_contiguo_e_marcacao_da_pagina_alvo(self, *_):
        ctx = self._montar(_DelimitadorFalso(paginas=[3, 5]))
        self.assertEqual(ctx["paginas"], [3, 4, 5])
        self.assertTrue(ctx["via_delimitador"])
        self.assertIn("----- PAGINA 3 (contexto anterior) -----", ctx["texto"])
        self.assertIn("===== PAGINA 4 (PAGINA-ALVO — classifique o ato desta pagina) =====", ctx["texto"])
        self.assertIn("----- PAGINA 5 (contexto seguinte) -----", ctx["texto"])

    def test_sem_resposta_usa_a_pagina_isolada(self, *_):
        self.assertEqual(self._montar(_DelimitadorFalso(paginas=None))["paginas"], [4])

    def test_erro_no_delimitador_usa_a_pagina_isolada(self, *_):
        with self.assertLogs("apps.core.contexto", level="ERROR"):
            ctx = self._montar(_DelimitadorFalso(erro=RuntimeError("falhou")))
        self.assertEqual(ctx["paginas"], [4])

    def test_limites_de_caracteres(self, *_):
        ctx = self._montar(_DelimitadorFalso(paginas=[2, 6]), texto_alvo="X" * 9000)
        bloco_alvo = ctx["texto"].split("=====\n", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(len(bloco_alvo), contexto.CHARS_POR_PAGINA)  # 6.000 por pagina
        # 5 paginas x 6.000 + cabecalhos passa de 30.000: o texto e cortado no teto.
        self.assertEqual(len(ctx["texto"]), contexto.CHARS_TOTAL_MAX)
