# Acentua textos já gravados no banco (nomes/detalhes de etapas e fase das buscas).
# Os valores de `codigo`/`status`/`estado` (chaves lógicas) não mudam — só texto exibido.
from django.db import migrations

NOMES = {
    "Extracao IOMAT": "Extração IOMAT",
    "Deduplicacao": "Deduplicação",
    "Classificacao IA": "Classificação IA",
    "Indexacao full-text": "Indexação full-text",
    "Revisao humana": "Revisão humana",
}

DETALHES = {
    "consulta a API publica por ano": "consulta à API pública por ano",
    "API publica por ano": "API pública por ano",
    "elimina paginas repetidas do banco": "elimina páginas repetidas do banco",
    "elimina paginas ja classificadas/revisadas": "elimina páginas já classificadas/revisadas",
    "3 niveis: relevante / duvidoso / irrelevante": "3 níveis: relevante / duvidoso / irrelevante",
    "Postgres SearchVector em portugues": "Postgres SearchVector em português",
    "aguardando avaliacao dos duvidosos": "aguardando avaliação dos duvidosos",
}

FASES = {
    "Concluido": "Concluído",
    "Extraindo do IOMAT": "Extraindo do IOMAT",
    "Cancelado pelo usuario.": "Cancelado pelo usuário.",
}


def acentuar(apps, schema_editor):
    PipelineStage = apps.get_model("searches", "PipelineStage")
    SearchJob = apps.get_model("searches", "SearchJob")

    for antigo, novo in NOMES.items():
        PipelineStage.objects.filter(nome=antigo).update(nome=novo)
    for antigo, novo in DETALHES.items():
        PipelineStage.objects.filter(detalhe=antigo).update(detalhe=novo)
    for antigo, novo in FASES.items():
        if antigo != novo:
            SearchJob.objects.filter(fase_atual=antigo).update(fase_atual=novo)
    SearchJob.objects.filter(mensagem_progresso="Cancelado pelo usuario.").update(
        mensagem_progresso="Cancelado pelo usuário.",
    )


def reverter(apps, schema_editor):
    # Sem necessidade de desfazer texto exibido.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("searches", "0008_alter_pipelinestage_estado_alter_searchjob_status"),
    ]

    operations = [
        migrations.RunPython(acentuar, reverter),
    ]
