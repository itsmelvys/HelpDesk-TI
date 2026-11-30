"""Consome os eventos da fila (Redis Stream) e grava os avisos.

- Grupo de consumo + confirmação (XACK): o evento só sai da lista depois de gravado.
- Se este serviço cair, os eventos esperam na fila e são lidos na volta.
- Cada evento tem um id único no banco: se chegar repetido, é ignorado.
- Evento inválido vai para uma fila separada, para não travar os próximos.
"""
import json
import logging
from datetime import datetime
from threading import Event, Thread

import redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import REDIS_SENHA, REDIS_URL
from app.database import SessionLocal
from app.notificacoes import servico

log = logging.getLogger("uvicorn.error")
STREAM, MORTOS, GRUPO, CONSUMIDOR = "helpdesk:eventos", "helpdesk:eventos-invalidos", "notificacoes", "c1"


def texto(tipo: str, dados: dict) -> str:
    cid = int(dados["chamado_id"])
    if tipo == "ChamadoAberto":
        return f"Seu chamado #{cid} foi aberto. Prazo: {datetime.fromisoformat(dados['prazo_sla']):%d/%m %H:%M}."
    if tipo == "ChamadoAtribuido":
        return f"O chamado #{cid} foi atribuído a você."
    if tipo == "ChamadoResolvido":
        return f"Seu chamado #{cid} foi resolvido. Confirme se está tudo certo."
    raise ValueError(f"tipo desconhecido: {tipo}")


def tratar(db: Session, evento: dict) -> None:
    dados = json.loads(evento["dados"])
    try:
        servico.notificar(db, evento["tipo"], int(dados["destinatario_id"]), texto(evento["tipo"], dados),
                          evento_id=evento["evento_id"], criada_em=datetime.fromisoformat(evento["criado_em"]))
    except IntegrityError:
        db.rollback()  # repetido: já estava gravado


def criar_grupo(fila) -> None:
    try:
        fila.xgroup_create(STREAM, GRUPO, id="0", mkstream=True)
    except redis.ResponseError as erro:
        if "BUSYGROUP" not in str(erro):
            raise


def consumir(db: Session, fila, desde: str = ">", espera_ms: int | None = None) -> int:
    """Lê um lote. desde="0" relê o que foi entregue e não confirmado (queda no meio)."""
    lote = fila.xreadgroup(GRUPO, CONSUMIDOR, {STREAM: desde}, count=50, block=espera_ms)
    mensagens = lote[0][1] if lote else []
    for id_fila, evento in mensagens:
        try:
            tratar(db, evento)
            log.info("Evento %s recebido.", evento["tipo"])
        except (KeyError, ValueError, TypeError) as erro:
            log.warning("Evento inválido %s (%s); separado.", id_fila, type(erro).__name__)
            fila.xadd(MORTOS, {"id": id_fila, "evento": json.dumps(evento)}, maxlen=1000)
        fila.xack(STREAM, GRUPO, id_fila)
    return len(mensagens)


class Consumidor:
    def __init__(self):
        self._parar = Event()
        self._thread = Thread(target=self._rodar, name="consumidor", daemon=True)

    def iniciar(self) -> None:
        if REDIS_URL:
            self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3)

    def _rodar(self) -> None:
        fila = redis.Redis.from_url(REDIS_URL, password=REDIS_SENHA or None, decode_responses=True,
                                    socket_timeout=5, socket_connect_timeout=2, retry=None)
        while not self._parar.is_set():
            try:
                criar_grupo(fila)
                with SessionLocal() as db:
                    while consumir(db, fila, desde="0"):
                        pass
                while not self._parar.is_set():
                    with SessionLocal() as db:
                        consumir(db, fila, espera_ms=1000)
            except Exception as erro:  # a thread nunca pode morrer: os eventos esperam na fila
                log.warning("Fila indisponível (%s); nova tentativa em 2 s.", type(erro).__name__)
                self._parar.wait(2)
