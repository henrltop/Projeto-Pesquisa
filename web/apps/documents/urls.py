from django.urls import path

from . import views

app_name = "documents"

urlpatterns = [
    path("", views.document_list, name="list"),
    path("<int:pk>/", views.document_detail, name="detail"),
    path("<int:pk>/contexto/<int:pagina>/", views.document_contexto_pdf, name="contexto_pdf"),
    path("<int:pk>/pagina/<int:pagina>/pdf/", views.document_pagina_pdf, name="pagina_pdf"),
    path("<int:pk>/gerar-metadados/", views.gerar_metadados, name="gerar_metadados"),
    path("<int:pk>/metadados/", views.salvar_metadados, name="salvar_metadados"),
]
