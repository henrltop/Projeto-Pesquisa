"""Executor de testes que bloqueia acesso a rede externa.

Garante que nenhum teste chame de verdade a OpenAI, o IOMAT, o Banco Central ou o
delimitador (o que gastaria credito e deixaria a suite dependente da internet). Se um
teste tentar, falha na hora com uma mensagem clara. Conexoes locais (localhost) seguem
liberadas.
"""
from __future__ import annotations

import socket

from django.test.runner import DiscoverRunner

_LOCAIS = {"localhost", "127.0.0.1", "::1"}


def _eh_local(host) -> bool:
    return not isinstance(host, str) or host in _LOCAIS or host.startswith("127.")


class RedeBloqueadaEmTeste(RuntimeError):
    pass


class SemRedeTestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._connect = socket.socket.connect
        self._connect_ex = socket.socket.connect_ex
        self._getaddrinfo = socket.getaddrinfo
        connect, connect_ex, getaddrinfo = self._connect, self._connect_ex, self._getaddrinfo

        def _bloquear(alvo):
            raise RedeBloqueadaEmTeste(
                f"Um teste tentou acessar a rede ({alvo}). Simule a chamada com unittest.mock."
            )

        def connect_bloqueado(sock, endereco, *args, **kwargs):
            if sock.family == getattr(socket, "AF_UNIX", None) or _eh_local(endereco[0] if isinstance(endereco, tuple) else endereco):
                return connect(sock, endereco, *args, **kwargs)
            _bloquear(endereco)

        def connect_ex_bloqueado(sock, endereco, *args, **kwargs):
            if sock.family == getattr(socket, "AF_UNIX", None) or _eh_local(endereco[0] if isinstance(endereco, tuple) else endereco):
                return connect_ex(sock, endereco, *args, **kwargs)
            _bloquear(endereco)

        def getaddrinfo_bloqueado(host, *args, **kwargs):
            if _eh_local(host):
                return getaddrinfo(host, *args, **kwargs)
            _bloquear(host)

        socket.socket.connect = connect_bloqueado
        socket.socket.connect_ex = connect_ex_bloqueado
        socket.getaddrinfo = getaddrinfo_bloqueado

    def teardown_test_environment(self, **kwargs):
        socket.socket.connect = self._connect
        socket.socket.connect_ex = self._connect_ex
        socket.getaddrinfo = self._getaddrinfo
        super().teardown_test_environment(**kwargs)
