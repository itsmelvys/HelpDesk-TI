def ativo(patrimonio="PAT-1", tipo="computador", setor="TI"):
    return {"patrimonio": patrimonio, "tipo": tipo, "descricao": "Equipamento", "setor": setor}


def test_tecnico_cadastra_ativo_e_filtra_por_setor(cliente, contas):
    h = contas["carla"]["headers"]
    cliente.post("/ativos", headers=h, json=ativo("PAT-1", "impressora", "RH"))
    cliente.post("/ativos", headers=h, json=ativo("PAT-2"))
    assert len(cliente.get("/ativos", params={"setor": "RH"}, headers=h).json()) == 1


def test_solicitante_nao_cadastra_ativo(cliente, contas):
    assert cliente.post("/ativos", headers=contas["ana"]["headers"], json=ativo()).status_code == 403


def test_patrimonio_repetido(cliente, contas):
    h = contas["admin"]["headers"]
    assert cliente.post("/ativos", headers=h, json=ativo()).status_code == 201
    assert cliente.post("/ativos", headers=h, json=ativo()).status_code == 422


def test_ativo_inexistente(cliente, contas):
    assert cliente.get("/ativos/99", headers=contas["ana"]["headers"]).status_code == 404


def test_campo_extra_e_recusado(cliente, contas):
    assert cliente.post("/ativos", headers=contas["carla"]["headers"], json={**ativo(), "id": 7}).status_code == 422
