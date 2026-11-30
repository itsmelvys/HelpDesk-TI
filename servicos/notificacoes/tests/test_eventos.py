import json

import fakeredis
import pytest

from app import consumidor

BASE = {"criado_em": "2026-11-30T10:00:00"}


@pytest.fixture
def fila():
    f = fakeredis.FakeRedis(decode_responses=True)
    consumidor.criar_grupo(f)
    consumidor.criar_grupo(f)  # criar de novo não dá erro
    return f


def publicar(fila, tipo="ChamadoResolvido", evento_id="e1", destinatario=2, **extra):
    fila.xadd(consumidor.STREAM, {**BASE, "tipo": tipo, "evento_id": evento_id,
                                  "dados": json.dumps({"chamado_id": 7, "destinatario_id": destinatario, **extra})})


def avisos(cliente, contas, quem="ana"):
    return cliente.get("/notificacoes", headers=contas[quem]["headers"]).json()


@pytest.mark.parametrize("tipo,trecho", [("ChamadoAberto", "Prazo: 30/11 18:00"), ("ChamadoAtribuido", "atribuído a você"),
                                         ("ChamadoResolvido", "foi resolvido")])
def test_evento_vira_aviso(cliente, contas, sessao, fila, tipo, trecho):
    publicar(fila, tipo, prazo_sla="2026-11-30T18:00:00")
    with sessao() as db:
        assert consumidor.consumir(db, fila) == 1
    [aviso] = avisos(cliente, contas)
    assert aviso["tipo"] == tipo and trecho in aviso["mensagem"] and "#7" in aviso["mensagem"]
    assert fila.xpending(consumidor.STREAM, consumidor.GRUPO)["pending"] == 0


def test_notificacoes_sao_so_do_proprio_usuario(cliente, contas, sessao, fila):
    publicar(fila)
    with sessao() as db:
        consumidor.consumir(db, fila)
    assert avisos(cliente, contas, "bia") == [] and avisos(cliente, contas, "admin") == []


def test_evento_repetido_e_ignorado(cliente, contas, sessao, fila):
    publicar(fila)
    publicar(fila)
    publicar(fila, evento_id="e2")
    with sessao() as db:
        consumidor.consumir(db, fila)
    assert len(avisos(cliente, contas)) == 2


def test_evento_invalido_nao_trava_os_proximos(cliente, contas, sessao, fila):
    fila.xadd(consumidor.STREAM, {"lixo": "1"})
    publicar(fila, tipo="Desconhecido", evento_id="e0")
    publicar(fila)
    with sessao() as db:
        consumidor.consumir(db, fila)
    assert len(avisos(cliente, contas)) == 1
    assert fila.xlen(consumidor.MORTOS) == 2


def test_queda_antes_de_confirmar_nao_perde_o_evento(cliente, contas, sessao, fila):
    publicar(fila)
    fila.xreadgroup(consumidor.GRUPO, consumidor.CONSUMIDOR, {consumidor.STREAM: ">"})  # leu e caiu
    with sessao() as db:
        assert consumidor.consumir(db, fila, desde="0") == 1
    assert len(avisos(cliente, contas)) == 1


def test_eventos_publicados_com_o_servico_parado(cliente, contas, sessao):
    f = fakeredis.FakeRedis(decode_responses=True)
    publicar(f)  # o grupo ainda nem existe
    consumidor.criar_grupo(f)
    with sessao() as db:
        consumidor.consumir(db, f)
    assert len(avisos(cliente, contas)) == 1
