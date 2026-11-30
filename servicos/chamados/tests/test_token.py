"""Este serviço confere o token sozinho, sem confiar no gateway."""
import pytest

from tests.conftest import criar_token

ROTA = "/chamados"


def test_sem_token(cliente):
    assert cliente.get(ROTA).status_code == 401
    assert cliente.get(ROTA + "/1").status_code == 401
    assert cliente.post(ROTA, json={}).status_code == 401


@pytest.mark.parametrize("token", [
    "qualquer-coisa",
    criar_token(1, "admin", segredo="segredo-de-outra-pessoa-com-mais-de-32-caracteres"),
    criar_token(1, "admin", segredo=None, algoritmo="none"),
    criar_token(1, "admin", minutos=-1),
    criar_token(1, "admin", emissor="outro-sistema"),
    criar_token(1, "superusuario"),
    criar_token("abc", "admin"),
], ids=["lixo", "outro-segredo", "alg-none", "vencido", "outro-emissor", "perfil-inventado", "sub-invalido"])
def test_token_recusado(cliente, token):
    assert cliente.get(ROTA, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_valido(cliente, contas):
    assert cliente.get(ROTA, headers=contas["ana"]["headers"]).status_code == 200


def test_saude_e_cabecalhos(cliente):
    r = cliente.get("/saude")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"


def test_requisicao_grande_demais(cliente, contas):
    assert cliente.post(ROTA, headers=contas["carla"]["headers"], content="x" * 70000).status_code == 413
