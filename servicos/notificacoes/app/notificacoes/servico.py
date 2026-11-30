"""Regras do módulo de notificações. É a porta pública do módulo."""
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.notificacoes.modelos import Notificacao


def notificar(db: Session, tipo: str, destinatario_id: int, mensagem: str, evento_id: str,
              criada_em: datetime) -> Notificacao:
    """Registra um aviso. No mundo real, aqui seria enviado um e-mail ou SMS."""
    aviso = Notificacao(
        tipo=tipo, destinatario_id=destinatario_id, mensagem=mensagem,
        evento_id=evento_id, criada_em=criada_em,
    )
    db.add(aviso)
    db.commit()
    db.refresh(aviso)
    return aviso


def listar(db: Session, destinatario_id: int) -> list[Notificacao]:
    return list(db.scalars(
        select(Notificacao).where(Notificacao.destinatario_id == destinatario_id).order_by(Notificacao.id)
    ))
