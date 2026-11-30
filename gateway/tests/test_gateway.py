import json
import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main


class Rede:
    def __init__(self):
        self.pedidos, self.fora, self.lento = [], set(), set()

    async def responder(self, pedido):
        nome = next(n for n, (_, url) in main.SERVICOS.items() if httpx.URL(url).port == pedido.url.port)
        if nome in self.fora:
            raise httpx.ConnectError("recusado")
        if nome in self.lento:
            raise httpx.ReadTimeout("lento")
        self.pedidos.append((nome, pedido))
        if pedido.url.path == "/openapi.json":
            return httpx.Response(200, json={"paths": {f"/{nome}": {}}, "components": {"schemas": {nome: {}}}})
        return httpx.Response(200, json={"servico": nome, "eventos_pendentes": 0}, headers={"server": "interno"})


@pytest.fixture
def rede(monkeypatch):
    r = Rede()
    monkeypatch.setattr(main, "criar_cliente", lambda: httpx.AsyncClient(transport=httpx.MockTransport(r.responder)))
    return r


@pytest.fixture
def cliente(rede):
    with TestClient(main.app) as c:
        yield c


@pytest.mark.parametrize("rota,servico", [("/auth/eu", "usuarios"), ("/usuarios/1", "usuarios"), ("/ativos", "inventario"),
                                          ("/chamados/painel", "chamados"), ("/notificacoes", "notificacoes")])
def test_encaminha_para_o_servico_certo(cliente, rota, servico):
    assert cliente.get(rota).json()["servico"] == servico


def test_repassa_metodo_corpo_token_e_consulta(cliente, rede):
    cliente.patch("/chamados/1/status?a=b%20c", json={"status": "fechado"}, headers={"Authorization": "Bearer x"})
    _, p = rede.pedidos[0]
    assert p.method == "PATCH" and json.loads(p.content) == {"status": "fechado"}
    assert p.headers["authorization"] == "Bearer x" and p.url.raw_path == b"/chamados/1/status?a=b%20c"


def test_nao_confia_em_cabecalhos_do_cliente(cliente, rede):
    r = cliente.get("/usuarios", headers={"X-Forwarded-For": "1.2.3.4", "X-Request-ID": "forjado", "Cookie": "a=b"})
    _, p = rede.pedidos[0]
    assert p.headers["x-forwarded-for"] == "testclient" and "cookie" not in p.headers
    assert p.headers["x-request-id"] == r.headers["x-request-id"] != "forjado"
    assert "server" not in r.headers


@pytest.mark.parametrize("rota", ["/admin", "/chamados/%2e%2e/saude", "/chamados/..%2fopenapi.json", "/interno/saude"])
def test_rotas_desconhecidas_nao_chegam_aos_servicos(cliente, rede, rota):
    assert cliente.get(rota).status_code in (404,)
    assert rede.pedidos == []


def test_servico_fora_do_ar_nao_derruba_os_outros(cliente, rede):
    rede.fora.add("inventario")
    r = cliente.get("/ativos")
    assert r.status_code == 503 and "Inventário" in r.json()["detail"]
    assert cliente.get("/chamados").status_code == 200 and cliente.get("/usuarios").status_code == 200


def test_servico_lento_responde_503(cliente, rede):
    rede.lento.add("chamados")
    assert cliente.get("/chamados").status_code == 503


def test_saude_mostra_quem_esta_no_ar(cliente, rede):
    assert cliente.get("/saude").json()["status"] == "ok"
    rede.fora.add("notificacoes")
    s = cliente.get("/saude").json()
    assert s["status"] == "parcial"
    assert s["servicos"]["notificacoes"]["no_ar"] is False and s["servicos"]["usuarios"]["no_ar"] is True


def test_docs_junta_os_servicos_no_ar(cliente, rede):
    rede.fora.add("inventario")
    assert set(cliente.get("/openapi.json").json()["paths"]) == {"/usuarios", "/chamados", "/notificacoes"}
    assert cliente.get("/docs").status_code == 200


def test_requisicao_grande_demais(cliente, rede):
    assert cliente.post("/chamados", content="x" * 70000).status_code == 413
    assert cliente.post("/chamados", content=(b"x" * 1000 for _ in range(70))).status_code == 413  # em pedaços
    assert rede.pedidos == []


def test_cabecalhos_de_seguranca(cliente):
    r = cliente.get("/")
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert cliente.get("/chamados", headers={"Authorization": "Bearer x"}).headers["cache-control"] == "no-store"


def test_tela_escapa_o_html_e_respeita_a_csp():
    web = Path(main.__file__).parent / "web"
    js, html = ((web / n).read_text(encoding="utf-8") for n in ("app.js", "index.html"))
    assert "const esc =" in js
    for texto in (js, html):
        assert not re.search(r"\son\w+=|\sstyle=", texto)


def test_tela_usa_so_ids_que_existem():
    web = Path(main.__file__).parent / "web"
    js, html = ((web / n).read_text(encoding="utf-8") for n in ("app.js", "index.html"))
    usados = set(re.findall(r'\$\("([\w-]+)"\)', js))
    assert usados <= set(re.findall(r'id="([\w-]+)"', html))
