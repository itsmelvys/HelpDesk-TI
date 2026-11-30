"""Publicação de eventos com caixa de saída (transactional outbox).

1. O evento é gravado na MESMA transação do chamado: ou salva os dois, ou nenhum.
2. Uma thread envia os eventos pendentes para o Redis Stream e só então os apaga.

Se o Redis cair, os chamados continuam sendo abertos e os eventos esperam no
banco. Um evento pode ser enviado duas vezes (queda entre enviar e apagar), por
isso leva um id único e quem consome ignora repetidos.
"""
import json
import logging
from datetime import datetime
from threading import Event, Thread
from uuid import uuid4

import redis
from sqlalchemy import DateTime, String, Text, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.config import REDIS_SENHA, REDIS_URL
from app.database import Base, SessionLocal

log = logging.getLogger("uvicorn.error")
STREAM = "helpdesk:eventos"


class EventoPendente(Base):
    __tablename__ = "eventos_pendentes"

    id: Mapped[int] = mapped_column(primary_key=True)
    evento_id: Mapped[str] = mapped_column(String(36), unique=True)
    tipo: Mapped[str] = mapped_column(String(40))
    dados: Mapped[str] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(DateTime)


def registrar(db: Session, tipo: str, **dados) -> None:
    """Coloca o evento na caixa de saída. Quem chama faz o commit."""
    db.add(EventoPendente(evento_id=str(uuid4()), tipo=tipo, dados=json.dumps(dados), criado_em=datetime.now()))


def pendentes(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(EventoPendente)) or 0


def publicar_pendentes(db: Session, fila) -> int:
    """Envia os eventos na ordem em que aconteceram. Devolve quantos foram."""
    eventos = list(db.scalars(select(EventoPendente).order_by(EventoPendente.id).limit(50)))
    for e in eventos:
        fila.xadd(STREAM, {"evento_id": e.evento_id, "tipo": e.tipo, "dados": e.dados,
                           "criado_em": e.criado_em.isoformat()}, maxlen=10_000)
        db.delete(e)
        db.commit()
    return len(eventos)


class Publicador:
    def __init__(self):
        self._parar = Event()
        self._thread = Thread(target=self._rodar, name="publicador", daemon=True)

    def iniciar(self) -> None:
        if REDIS_URL:
            self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3)

    def _rodar(self) -> None:
        fila = redis.Redis.from_url(REDIS_URL, password=REDIS_SENHA or None, socket_timeout=2,
                                    socket_connect_timeout=2, retry=None)
        fora_do_ar = False
        while not self._parar.is_set():
            try:
                with SessionLocal() as db:
                    publicar_pendentes(db, fila)
                if fora_do_ar:
                    log.info("Fila de volta: eventos pendentes enviados.")
                fora_do_ar = False
            except Exception as erro:  # a thread nunca pode morrer: os eventos ficam no banco
                if not fora_do_ar:
                    log.warning("Fila fora do ar (%s); eventos guardados no banco.", type(erro).__name__)
                fora_do_ar = True
            self._parar.wait(2 if fora_do_ar else 0.5)
