from django.contrib import admin

from .models import Classification, Document, DocumentMetadata


class ClassificationInline(admin.TabularInline):
    model = Classification
    extra = 0
    fields = ("classificacao", "tipo_ato", "justificativa", "modelo_ia", "termo_buscado", "created_at")
    readonly_fields = fields
    can_delete = False
    show_change_link = True


class DocumentMetadataInline(admin.StackedInline):
    model = DocumentMetadata
    extra = 0
    can_delete = False
    readonly_fields = ("gerado_por_ia", "modelo_ia", "resposta_crua", "created_at", "updated_at")


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("id", "ano", "edicao_id", "pagina", "nome_edicao", "primeiro_visto_em")
    list_filter = ("ano", "tipo_edicao")
    search_fields = ("edicao_id", "nome_edicao", "texto_bruto")
    inlines = [ClassificationInline, DocumentMetadataInline]
    readonly_fields = ("primeiro_visto_em", "ultima_atualizacao")


@admin.register(Classification)
class ClassificationAdmin(admin.ModelAdmin):
    list_display = ("id", "document", "classificacao", "tipo_ato", "termo_buscado", "created_at")
    list_filter = ("classificacao", "modelo_ia")
    search_fields = ("tipo_ato", "justificativa", "termo_buscado")
    readonly_fields = ("prompt_enviado", "resposta_crua", "created_at")


@admin.register(DocumentMetadata)
class DocumentMetadataAdmin(admin.ModelAdmin):
    list_display = ("id", "document", "tipo_ato", "esfera_legislativa", "gerado_por_ia", "editado_manualmente", "updated_at")
    list_filter = ("esfera_legislativa", "gerado_por_ia", "editado_manualmente")
    search_fields = ("tipo_ato", "ente_emissor", "ementa", "numero_identificacao")
    readonly_fields = ("resposta_crua", "created_at", "updated_at")
