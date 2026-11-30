"""Falhas dos outros serviços e da fila."""
import time

import fakeredis
import httpx
import pytest
import redis

from app import clientes, eventos
from app.clientes import http as modulo_http
from app.database import Base


def abrir(cliente, contas, ativo_id=1):
    return cliente.post("/chamados", headers=contas["ana"]["headers"], json={
        "titulo": "PC não liga", "descricao": "Nada acontece", "prioridade": "alta", "ativo_id": ativo_id})


def recusar(pedido):
    raise httpx.ConnectError("recusado")


def test_repassa_o_token_e_o_id_da_requisicao(cliente, contas, rede):
    h = {**contas["ana"]["headers"], "X-Request-ID": "abc123"}
    cliente.post("/chamados", headers=h, json={"titulo": "Teste", "descricao": "Teste", "prioridade": "baixa", "ativo_id": 1})
    assert rede.pedidos[0].headers["authorization"] == h["Authorization"]
    assert rede.pedidos[0].headers["x-request-id"] == "abc123"


@pytest.mark.parametrize("falha", [recusar, lambda p: httpx.Response(500), lambda p: httpx.Response(200, text="<html>")],
                         ids=["conexao", "erro-500", "resposta-invalida"])
def test_inventario_fora_do_ar_responde_503(cliente, contas, rede, falha):
    rede.falha = falha
    r = abrir(cliente, contas)
    assert r.status_code == 503 and "Inventário está fora do ar" in r.json()["detail"]
    # nada foi gravado pela metade, e o que não depende do Inventário continua no ar
    assert cliente.get("/chamados", headers=contas["ana"]["headers"]).json() == []
    assert abrir(cliente, contas, ativo_id=None).status_code == 201


def test_usuarios_fora_do_ar_responde_503_e_nao_atribui(cliente, contas, rede):
    cid = abrir(cliente, contas).json()["id"]
    rede.falha = recusar
    r = cliente.patch(f"/chamados/{cid}/atribuir", headers=contas["carla"]["headers"], json={"tecnico_id": 4})
    assert r.status_code == 503 and "Usuários" in r.json()["detail"]
    assert cliente.get(f"/chamados/{cid}", headers=contas["carla"]["headers"]).json()["status"] == "aberto"


def test_servico_lento_respeita_o_tempo_limite(cliente, contas, rede, monkeypatch):
    monkeypatch.setattr(modulo_http, "HTTP_TIMEOUT", 0.2)

    def lento(pedido):
        time.sleep(2)
        return httpx.Response(200, json={"id": 1})
    rede.falha = lento
    inicio = time.monotonic()
    assert abrir(cliente, contas).status_code == 503
    assert time.monotonic() - inicio < 1.5


def test_disjuntor_abre_para_de_chamar_e_fecha_sozinho(cliente, contas, rede):
    d = clientes.inventario.disjuntor
    rede.falha = recusar
    for _ in range(d.max_falhas):
        abrir(cliente, contas)
    chamadas = len(rede.pedidos)
    assert abrir(cliente, contas).status_code == 503
    assert len(rede.pedidos) == chamadas  # nem tentou
    assert cliente.get("/saude").json()["disjuntores_abertos"] == ["Inventário"]

    rede.falha, d._liberado_em = None, 0  # o serviço voltou e a espera acabou
    assert cliente.get("/saude").json()["disjuntores_abertos"] == []  # não anuncia falha antiga
    assert abrir(cliente, contas).status_code == 201
    assert cliente.get("/saude").json()["disjuntores_abertos"] == []


def test_token_recusado_pelo_outro_servico_vira_401(cliente, contas, rede):
    rede.falha = lambda p: httpx.Response(401, json={})
    assert abrir(cliente, contas).status_code == 401


def test_fila_fora_do_ar_guarda_e_depois_envia(cliente, contas, sessao):
    servidor = fakeredis.FakeServer()
    fila = fakeredis.FakeRedis(server=servidor, decode_responses=True)
    servidor.connected = False
    assert abrir(cliente, contas).status_code == 201  # o chamado abre mesmo sem fila
    with sessao() as db:
        with pytest.raises(redis.RedisError):
            eventos.publicar_pendentes(db, fila)
        assert eventos.pendentes(db) == 1
        servidor.connected = True
        assert eventos.publicar_pendentes(db, fila) == 1
        assert eventos.pendentes(db) == 0
    assert fila.xrange(eventos.STREAM)[0][1]["tipo"] == "ChamadoAberto"


def test_sem_chaves_estrangeiras_para_outros_servicos():
    tabelas = set(Base.metadata.tables)
    assert tabelas == {"chamados", "comentarios", "eventos_pendentes"}
    destinos = {fk.target_fullname for t in Base.metadata.tables.values() for fk in t.foreign_keys}
    assert destinos == {"chamados.id"}
