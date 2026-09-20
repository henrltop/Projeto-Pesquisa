from django.shortcuts import render


class TemplateErrorMiddleware:
    """Troca o corpo de respostas 405 (Method Not Allowed) pelo template tematizado.

    @require_http_methods (usado em varios endpoints so-POST do projeto) devolve
    HttpResponseNotAllowed direto, sem passar por nenhum handler/template — diferente de
    400/403/404/500, que o Django ja resolve via 400.html/403.html/404.html/500.html.
    Preserva o header 'Allow' que o Django ja calculou com os metodos permitidos.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code == 405:
            allow = response.get("Allow", "")
            tematizada = render(request, "405.html", status=405)
            if allow:
                tematizada["Allow"] = allow
            return tematizada
        return response
