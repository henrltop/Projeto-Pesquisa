from decimal import Decimal

from django.conf import settings
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.urls import reverse


class Document(models.Model):
    """Pagina unica do Diario Oficial. Identidade = (edicao_id, pagina)."""

    edicao_id = models.CharField(max_length=64, db_index=True)
    tipo_edicao = models.PositiveSmallIntegerField(default=1)
    pagina = models.PositiveIntegerField()
    ano = models.PositiveIntegerField(db_index=True)

    nome_edicao = models.CharField(max_length=200, blank=True, default="")
    data_pub = models.CharField(max_length=32, blank=True, default="")
    link_oficial = models.URLField(max_length=600, blank=True, default="")

    texto_bruto = models.TextField(blank=True, default="")
    caminho_pdf = models.CharField(max_length=500, blank=True, default="")

    primeiro_visto_em = models.DateTimeField(auto_now_add=True)
    ultima_atualizacao = models.DateTimeField(auto_now=True)

    # Indice full-text (apenas populado em Postgres; em SQLite fica None).
    search_vector = SearchVectorField(null=True, blank=True)

    class Meta:
        unique_together = (("edicao_id", "pagina"),)
        indexes = [
            models.Index(fields=["ano"]),
            models.Index(fields=["edicao_id"]),
        ]
        ordering = ("-primeiro_visto_em",)

    def __str__(self) -> str:
        return f"Edição {self.edicao_id} / pág {self.pagina} ({self.ano})"

    def get_absolute_url(self) -> str:
        return reverse("documents:detail", args=[self.pk])

    def url_publica(self, request=None) -> str:
        """URL absoluta e citavel do documento (citacao ABNT, exportacao, QR Code).

        Prioriza settings.SITE_URL, para o link sair com o dominio publico mesmo fora de
        uma requisicao (exportacao em lote, task). Sem ele, usa o host da requisicao; sem
        nenhum dos dois, so o caminho relativo.
        """
        caminho = self.get_absolute_url()
        if settings.SITE_URL:
            return f"{settings.SITE_URL}{caminho}"
        if request is not None:
            return request.build_absolute_uri(caminho)
        return caminho

    @property
    def classificacao_atual(self) -> "Classification | None":
        return self.classificacoes.order_by("-created_at").first()

    @property
    def review_final(self) -> "reviews.Review | None":  # type: ignore[name-defined]
        # Evita import circular; a relacao e definida em apps.reviews.Review.document
        return self.reviews.order_by("-created_at").first() if hasattr(self, "reviews") else None

    @property
    def estado(self) -> str:
        """Estado consolidado do documento para filtros e dashboards."""
        review = self.review_final
        if review:
            if review.decisao == "super_relevante":
                return "super_relevante_manual"
            if review.decisao == "aprovado":
                return "aprovado_manual"
            if review.decisao == "ressalva":
                return "ressalva_manual"
            return "rejeitado_manual"
        classificacao = self.classificacao_atual
        if not classificacao:
            return "aguardando_ia"
        return f"{classificacao.classificacao}_ia"

    @property
    def precisa_revisao_manual(self) -> bool:
        c = self.classificacao_atual
        return bool(c and c.classificacao == Classification.Classificacao.DUVIDOSO and not self.review_final)


class Classification(models.Model):
    class Classificacao(models.TextChoices):
        SUPER_RELEVANTE = "super_relevante", "Super Relevante"
        RELEVANTE = "relevante", "Relevante"
        DUVIDOSO = "duvidoso", "Duvidoso"
        IRRELEVANTE = "irrelevante", "Irrelevante"
        # Falha de formato: o modelo nao devolveu JSON valido com o campo
        # 'classificacao'. Guardamos a resposta_crua mesmo assim, para auditar
        # no benchmark de modelos. Nao e uma decisao de relevancia.
        ERRO = "erro", "Erro (formato)"

    document = models.ForeignKey(
        Document, on_delete=models.CASCADE, related_name="classificacoes",
    )
    search_job = models.ForeignKey(
        "searches.SearchJob", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="classificacoes",
    )
    termo_buscado = models.CharField(max_length=300, blank=True, default="")

    classificacao = models.CharField(max_length=20, choices=Classificacao.choices, db_index=True)
    tipo_ato = models.CharField(max_length=120, blank=True, default="")
    justificativa = models.TextField(blank=True, default="")

    prompt_enviado = models.TextField(blank=True, default="")
    resposta_crua = models.TextField(blank=True, default="")
    modelo_ia = models.CharField(max_length=64, blank=True, default="")
    tokens_input = models.PositiveIntegerField(null=True, blank=True)
    tokens_output = models.PositiveIntegerField(null=True, blank=True)
    com_contexto = models.BooleanField(default=False, db_index=True)
    paginas_contexto = models.CharField(max_length=120, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["classificacao"])]
        verbose_name = "Classificação IA"
        verbose_name_plural = "Classificações IA"

    def __str__(self) -> str:
        return f"{self.document} -> {self.get_classificacao_display()}"


class DocumentMetadata(models.Model):
    """Metadados bibliograficos estruturados de um documento, para exportacao em planilha.

    Preenchidos sob demanda (extracao por IA + edicao humana), apenas para documentos ja
    marcados como relevantes na revisao humana. Ver apps.reviews.models.Review.eh_relevante.
    """

    class EsferaLegislativa(models.TextChoices):
        FEDERAL = "federal", "Federal"
        ESTADUAL = "estadual", "Estadual"
        MUNICIPAL = "municipal", "Municipal"
        OUTRO = "outro", "Outro"

    document = models.OneToOneField(
        Document, on_delete=models.CASCADE, related_name="metadata",
    )

    tipo_ato = models.CharField(max_length=120, blank=True, default="")
    numero_identificacao = models.CharField(max_length=200, blank=True, default="")
    local_emissao = models.CharField(max_length=200, blank=True, default="")
    data_emissao = models.CharField(max_length=100, blank=True, default="")
    esfera_legislativa = models.CharField(
        max_length=20, choices=EsferaLegislativa.choices, blank=True, default="",
    )
    esfera_abrangencia = models.CharField(max_length=300, blank=True, default="")
    ente_emissor = models.CharField(max_length=300, blank=True, default="")
    ente_emissor_assinante = models.CharField(max_length=300, blank=True, default="")
    ementa = models.TextField(blank=True, default="")
    resumo_verbete = models.TextField(blank=True, default="")
    elementos_tematicos = models.TextField(blank=True, default="")

    gerado_por_ia = models.BooleanField(default=False)
    modelo_ia = models.CharField(max_length=64, blank=True, default="")
    resposta_crua = models.TextField(blank=True, default="")
    editado_manualmente = models.BooleanField(default=False)
    tokens_input = models.PositiveIntegerField(null=True, blank=True)
    tokens_output = models.PositiveIntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Metadados do documento"
        verbose_name_plural = "Metadados dos documentos"

    def __str__(self) -> str:
        return f"Metadados de {self.document}"

    @property
    def custo_estimado_usd(self) -> "Decimal | None":
        """Espelha o calculo de apps.core.tasks (mesmas settings de preco por 1M tokens)."""
        if self.tokens_input is None and self.tokens_output is None:
            return None
        preco_input = Decimal(str(getattr(settings, "OPENAI_PRECO_INPUT_POR_1M", "0.75")))
        preco_output = Decimal(str(getattr(settings, "OPENAI_PRECO_OUTPUT_POR_1M", "4.50")))
        total = (
            (Decimal(self.tokens_input or 0) / Decimal(1_000_000)) * preco_input
            + (Decimal(self.tokens_output or 0) / Decimal(1_000_000)) * preco_output
        )
        return total.quantize(Decimal("0.0001"))
