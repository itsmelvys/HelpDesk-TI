"""Limite de tentativas de login.

O contador fica no Redis, compartilhado entre instâncias e preservado quando o
serviço reinicia. Se o Redis cair, um contador em memória assume: o login
continua no ar e continua protegido.
"""
import logging
import time
from collections import defaultdict
from threading import Lock

import redis

from app.config import LOGIN_JANELA_SEGUNDOS, LOGIN_MAX_FALHAS, REDIS_SENHA, REDIS_URL

log = logging.getLogger("uvicorn.error")
_falhas: dict[str, list[float]] = defaultdict(list)
_trava = Lock()
_redis = redis.Redis.from_url(
    REDIS_URL, password=REDIS_SENHA or None, socket_timeout=0.5, socket_connect_timeout=0.5, retry=None,
) if REDIS_URL else None


def _recentes(chave: str) -> list[float]:
    agora = time.monotonic()
    _falhas[chave] = [t for t in _falhas[chave] if agora - t < LOGIN_JANELA_SEGUNDOS]
    return _falhas[chave]


def _no_redis(operacao):
    """Executa no Redis; devolve None se ele estiver desligado ou fora do ar."""
    if _redis is None:
        return None
    try:
        return operacao(_redis)
    except redis.RedisError as erro:
        log.warning("Redis fora do ar (%s); limite de login em memória.", type(erro).__name__)
        return None


def bloqueado(chave: str) -> bool:
    total = int(_no_redis(lambda r: r.get(f"login:{chave}")) or 0)
    with _trava:
        return max(total, len(_recentes(chave))) >= LOGIN_MAX_FALHAS


def registrar_falha(chave: str) -> None:
    def somar(r):
        with r.pipeline() as p:
            p.incr(f"login:{chave}")
            p.expire(f"login:{chave}", LOGIN_JANELA_SEGUNDOS)
            p.execute()
    _no_redis(somar)
    with _trava:
        _recentes(chave).append(time.monotonic())


def limpar(chave: str) -> None:
    _no_redis(lambda r: r.delete(f"login:{chave}"))
    with _trava:
        _falhas.pop(chave, None)


def limpar_tudo() -> None:
    with _trava:
        _falhas.clear()
