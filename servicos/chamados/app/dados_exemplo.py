"""Chamados de exemplo (só para aula), criados quando o banco está vazio.

Os ids são os dos dados de exemplo de Usuários e Inventário. Aqui gravamos direto
no nosso banco: ao iniciar, os outros serviços podem ainda não estar no ar.
"""
from datetime import datetime

from sqlalchemy.orm import Session

from app import eventos
from app.chamados import repositorio
from app.chamados.modelos import Chamado
from app.chamados.servico import calcular_prazo

ANA, BRUNO, CARLA = 2, 3, 4
DESKTOP, IMPRESSORA = 1, 2


def carregar(db: Session) -> None:
    if repositorio.listar(db):
        return
    agora = datetime.now()
    for titulo, descricao, prioridade, solicitante, tecnico, ativo in [
        ("Computador não liga", "Apertei o botão e nada acontece.", "alta", ANA, CARLA, DESKTOP),
        ("Impressora atolando papel", "Atola a cada 3 folhas.", "media", BRUNO, None, IMPRESSORA),
        ("Acesso ao sistema de RH", "Preciso de acesso para a nova estagiária.", "baixa", BRUNO, None, None),
    ]:
        chamado = Chamado(
            titulo=titulo, descricao=descricao, prioridade=prioridade, solicitante_id=solicitante,
            tecnico_id=tecnico, ativo_id=ativo, status="em_atendimento" if tecnico else "aberto",
            criado_em=agora, prazo_sla=calcular_prazo(prioridade, agora),
        )
        db.add(chamado)
        db.flush()
        eventos.registrar(db, "ChamadoAberto", chamado_id=chamado.id, destinatario_id=solicitante,
                          prazo_sla=chamado.prazo_sla.isoformat())
        if tecnico:
            eventos.registrar(db, "ChamadoAtribuido", chamado_id=chamado.id, destinatario_id=tecnico)
    db.commit()
