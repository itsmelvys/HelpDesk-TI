"""Cliente HTTP resiliente: tempo limite total, nova tentativa e disjuntor.

Disjuntor (circuit breaker): depois de algumas falhas seguidas, para de chamar
o serviço por alguns segundos e responde 503 na hora, sem fazer o usuário
esperar o timeout de novo. Passado esse tempo, deixa uma chamada de teste passar.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as TempoEsgotado
from contextvars import ContextVar
from threading import Lock

import httpx
from fastapi import HTTPException

from app.config import DISJUNTOR_ESPERA, DISJUNTOR_FALHAS, HTTP_TIMEOUT
from app.erros import NaoEncontrado, ServicoIndisponivel

log = logging.getLogger("uvicorn.error")
id_requisicao: ContextVar[str] = ContextVar("id_requisicao", default="-")


class Disjuntor:
    def __init__(self, max_falhas: int = DISJUNTOR_FALHAS, espera: float = DISJUNTOR_ESPERA):
        self.max_falhas, self.espera = max_falhas, espera
        self._falhas, self._liberado_em = 0, 0.0
        self._trava = Lock()

    @property
    def aberto(self) -> bool:
        return self._falhas >= self.max_falhas

    @property
    def recusando(self) -> bool:
        """Aberto e ainda dentro da espera. Depois dela, a próxima chamada testa o serviço."""
        return self.aberto and time.monotonic() < self._liberado_em

    def permite(self) -> bool:
        with self._trava:
            if not self.aberto:
                return True
            if time.monotonic() < self._liberado_em:
                return False
            # Meio-aberto: passa uma chamada de teste; as outras esperam o resultado dela
            self._liberado_em = time.monotonic() + self.espera
            return True

    def sucesso(self) -> None:
        with self._trava:
            self._falhas = 0

    def falha(self) -> None:
        with self._trava:
            self._falhas += 1
            if self.aberto:
                self._liberado_em = time.monotonic() + self.espera


class ClienteServico:
    def __init__(self, nome: str, url: str, transporte: httpx.BaseTransport | None = None):
        self.nome = nome
        self.disjuntor = Disjuntor()
        self._http = httpx.Client(base_url=url, timeout=HTTP_TIMEOUT, transport=transporte, trust_env=False)
        # Em outra thread, o limite vale também para a resolução do nome (DNS),
        # que o timeout do httpx não cobre quando o contêiner está parado.
        self._executor = ThreadPoolExecutor(max_workers=16, thread_name_prefix=f"http-{nome}")

    def _chamar(self, caminho: str, cabecalhos: dict) -> httpx.Response:
        for tentativa in (1, 2):
            try:
                return self._http.get(caminho, headers=cabecalhos)
            except httpx.ConnectError:
                if tentativa == 2:
                    raise
                time.sleep(0.1)  # pode ser só um reinício rápido (GET pode ser repetido)

    def obter(self, caminho: str, token: str) -> dict:
        indisponivel = ServicoIndisponivel(
            f"O serviço de {self.nome} está fora do ar. Tente de novo em instantes."
        )
        if not self.disjuntor.permite():
            raise indisponivel
        # Repassa o token do usuário: o outro serviço confere por conta própria
        cabecalhos = {"Authorization": f"Bearer {token}", "X-Request-ID": id_requisicao.get()}
        tarefa = self._executor.submit(self._chamar, caminho, cabecalhos)
        try:
            resposta = tarefa.result(timeout=HTTP_TIMEOUT)
            if resposta.status_code >= 500:
                raise httpx.HTTPError(f"status {resposta.status_code}")
            dados = resposta.json()
        except (httpx.HTTPError, TempoEsgotado, ValueError) as erro:
            tarefa.cancel()
            self.disjuntor.falha()
            log.warning("[%s] %s falhou: %s", id_requisicao.get(), self.nome, type(erro).__name__)
            raise indisponivel from erro
        self.disjuntor.sucesso()

        if resposta.status_code == 404:
            raise NaoEncontrado(dados.get("detail", "Registro não encontrado."))
        if resposta.status_code == 401:
            raise HTTPException(401, "Faça login para continuar.", headers={"WWW-Authenticate": "Bearer"})
        if resposta.status_code != 200:
            raise ServicoIndisponivel(f"O serviço de {self.nome} recusou a consulta.")
        return dados
