from django.shortcuts import render


def csrf_failure(request, reason=""):
    """View customizada para falha de CSRF (token expirado/sessao antiga), usada via
    settings.CSRF_FAILURE_VIEW.

    Sem isso o Django mostra a pagina bruta padrao dele (django.views.csrf.csrf_failure),
    fora do tema do site — falha de CSRF nao passa pelo handler403/403.html, tem sua propria
    view configuravel.
    """
    return render(
        request, "403.html",
        {"mensagem": "Sua sessão expirou ou a página ficou aberta por muito tempo. Recarregue e tente novamente."},
        status=403,
    )
