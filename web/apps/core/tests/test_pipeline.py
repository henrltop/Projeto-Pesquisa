"""Pipeline completo da busca (apps.core.tasks.process_search_job), com IOMAT, classificador
e download de PDF simulados: deduplicacao, modo benchmark, classe 'erro', falha de
infraestrutura, downloads e custo."""
import tempfile
from unittest import mock

from django.test import TestCase, override_settings

from apps.core.iomat_client import Hit
from apps.core.openai_client import Classificacao, ClassificacaoParseError
from apps.core.precos import custo_usd
from apps.core.tasks import process_search_job
from apps.core.tests import fabricas as f
from apps.documents.models import Classification, Document
from apps.searches.models import SearchJob


def _hit(edicao: str, texto: str) -> Hit:
    return Hit(edicao_id=edicao, tipo_edicao=1, pagina=1, ano=2001, data_pub="2001-05-10",
               nome_edicao=f"Edição {edicao}", texto_bruto=texto, link=f"https://iomat.exemplo/{edicao}")


class _ClassificadorFalso:
    """A classe vem do proprio texto do documento: SUPER, RELEVANTE, DUVIDOSO, IRRELEVANTE,
    ERRO-FORMATO (falha de formato) ou ERRO-REDE (falha de infraestrutura)."""

    def __init__(self, api_key, model, base_url=None):
        self.model = model

    def classificar(self, texto, palavra_chave, multipagina=False):
        if "ERRO-FORMATO" in texto:
            raise ClassificacaoParseError("sem classificacao", resposta_crua='{"resumo": "fora da tarefa"}')
        if "ERRO-REDE" in texto:
            raise ConnectionError("tempo esgotado")
        # IRRELEVANTE antes de RELEVANTE: a segunda palavra esta contida na primeira.
        marcadores = (("SUPER", "super_relevante"), ("IRRELEVANTE", "irrelevante"),
                      ("RELEVANTE", "relevante"), ("DUVIDOSO", "duvidoso"))
        classe = next(classe for marcador, classe in marcadores if marcador in texto)
        return Classificacao(classificacao=classe, tipo_ato="Portaria", justificativa="motivo",
                             prompt_usuario=f"Palavra-chave: '{palavra_chave}'.", resposta_crua="{}",
                             tokens_input=1000, tokens_output=100)


HITS = [
    _hit("701", "SUPER ato que cria curso"),
    _hit("702", "RELEVANTE portaria do curso"),
    _hit("703", "DUVIDOSO talvez"),
    _hit("704", "IRRELEVANTE licitação"),
    _hit("705", "ERRO-FORMATO"),
    _hit("706", "ERRO-REDE"),
]


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="lex-testes-"))
class PipelineTests(TestCase):
    def setUp(self):
        self.usuario = f.usuario()
        perfil = self.usuario.profile
        perfil.set_openai_key("sk-teste")
        perfil.save()

    def _rodar(self, hits, **campos_busca):
        campos_busca.setdefault("usar_delimitador", False)
        job = f.busca(self.usuario, **campos_busca)
        with mock.patch("apps.core.tasks.buscar_por_ano", side_effect=lambda termo, ano, exata=True: iter(hits)), \
                mock.patch("apps.core.tasks.OpenAIClassifier", _ClassificadorFalso), \
                mock.patch("apps.core.tasks.baixar_pdf", return_value=False) as baixar, \
                mock.patch("apps.core.tasks.logger"):  # silencia os erros esperados no log
            process_search_job(job.pk)
        job.refresh_from_db()
        return job, baixar

    def test_busca_completa(self):
        job, baixar = self._rodar(HITS)
        self.assertEqual(job.status, SearchJob.Status.CONCLUIDO)
        self.assertEqual(job.total_extraidos, 6)
        self.assertEqual((job.total_relevantes, job.total_duvidosos, job.total_descartados, job.total_erros),
                         (2, 1, 1, 2))
        # PDF so para super relevante, relevante e duvidoso
        self.assertEqual(baixar.call_count, 3)
        self.assertEqual(Classification.objects.filter(search_job=job).count(), 5)

    def test_falha_de_formato_grava_erro_com_a_resposta_crua(self):
        job, _ = self._rodar(HITS)
        erro = Classification.objects.get(search_job=job, document__edicao_id="705")
        self.assertEqual(erro.classificacao, "erro")
        self.assertEqual(erro.resposta_crua, '{"resumo": "fora da tarefa"}')
        self.assertEqual(erro.prompt_enviado, "")

    def test_falha_de_infraestrutura_nao_grava_classificacao(self):
        job, _ = self._rodar(HITS)
        self.assertFalse(Classification.objects.filter(document__edicao_id="706").exists())

    def test_custo_pelo_modelo_padrao_da_openai(self):
        job, _ = self._rodar(HITS)
        # 4 classificacoes aceitas x (1000 + 100 tokens) no gpt-6-luna
        self.assertEqual(job.custo_estimado_usd, custo_usd(4000, 400, "gpt-6-luna"))

    def test_modelo_local_fica_sem_custo(self):
        perfil = self.usuario.profile
        perfil.provider = perfil.Provider.OPENWEBUI
        perfil.modelo_selecionado = "qwen3:8b"
        perfil.openwebui_base_url = "http://localhost:3000"
        perfil.save()
        job, _ = self._rodar(HITS[:2])
        self.assertEqual(job.status, SearchJob.Status.CONCLUIDO)
        self.assertIsNone(job.custo_estimado_usd)
        self.assertEqual(Classification.objects.filter(search_job=job, modelo_ia="qwen3:8b").count(), 2)

    def test_deduplicacao_reaproveita_documento_ja_revisado(self):
        revisado = f.documento(edicao_id="701", pagina=1)
        f.revisao(revisado, self.usuario, "aprovado")
        job, _ = self._rodar(HITS[:2])
        self.assertEqual(job.total_reaproveitados, 1)
        self.assertFalse(Classification.objects.filter(search_job=job, document=revisado).exists())
        self.assertEqual(Document.objects.filter(edicao_id="701", pagina=1).count(), 1)  # nao duplica

    def test_modo_benchmark_reclassifica_mesmo_revisado(self):
        revisado = f.documento(edicao_id="701", pagina=1)
        f.revisao(revisado, self.usuario, "aprovado")
        job, _ = self._rodar(HITS[:2], forcar_reclassificacao=True)
        self.assertEqual(job.total_reaproveitados, 0)
        self.assertTrue(Classification.objects.filter(search_job=job, document=revisado).exists())
