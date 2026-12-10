from django.urls import path

from . import views

app_name = "documents"

urlpatterns = [
    path("", views.document_list, name="list"),
    # Exportacao da planilha de uma busca. Antes das rotas <int:pk> por clareza —
    # "exportar" nunca casaria com <int:pk>, que so aceita digitos.
    path("exportar/", views.exportar_busca, name="exportar"),
    path("exportar/gerar/", views.exportar_gerar, name="exportar_gerar"),
    path("exportar/csv/", views.exportar_csv, name="exportar_csv"),
    path("exportar/fichas/", views.exportar_fichas, name="exportar_fichas"),
    path("<int:pk>/", views.document_detail, name="detail"),
    path("<int:pk>/contexto/<int:pagina>/", views.document_contexto_pdf, name="contexto_pdf"),
    path("<int:pk>/pagina/<int:pagina>/pdf/", views.document_pagina_pdf, name="pagina_pdf"),
    # Imagem do cartao de compartilhamento (og:image) do documento publico.
    path("<int:pk>/previa.jpg", views.document_previa, name="previa"),
    path("<int:pk>/metadados/painel/", views.metadata_panel, name="metadata_panel"),
    path("<int:pk>/gerar-metadados/", views.gerar_metadados, name="gerar_metadados"),
    path("<int:pk>/metadados/", views.salvar_metadados, name="salvar_metadados"),
]
