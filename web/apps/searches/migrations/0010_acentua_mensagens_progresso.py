# Acentua mensagens de progresso já gravadas que contêm partes variáveis (números),
# por substituição de substring — complementa a 0009.
from django.db import migrations

TROCAS = [
    ("Pipeline concluido:", "Pipeline concluído:"),
    ("documentos extraidos", "documentos extraídos"),
    ("ja classificados", "já classificados"),
    ("Iniciando classificacao de", "Iniciando classificação de"),
]


def acentuar(apps, schema_editor):
    SearchJob = apps.get_model("searches", "SearchJob")
    PipelineStage = apps.get_model("searches", "PipelineStage")

    for job in SearchJob.objects.exclude(mensagem_progresso=""):
        novo = job.mensagem_progresso
        for antigo, certo in TROCAS:
            novo = novo.replace(antigo, certo)
        if novo != job.mensagem_progresso:
            job.mensagem_progresso = novo
            job.save(update_fields=["mensagem_progresso"])

    for st in PipelineStage.objects.exclude(mensagem=""):
        novo = st.mensagem
        for antigo, certo in TROCAS:
            novo = novo.replace(antigo, certo)
        if novo != st.mensagem:
            st.mensagem = novo
            st.save(update_fields=["mensagem"])


class Migration(migrations.Migration):
    dependencies = [
        ("searches", "0009_acentua_textos_gravados"),
    ]

    operations = [
        migrations.RunPython(acentuar, migrations.RunPython.noop),
    ]
