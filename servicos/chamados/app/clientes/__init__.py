"""Os outros serviços, vistos por Chamados. No monólito, eram chamadas de função."""
from app.clientes.http import ClienteServico
from app.config import INVENTARIO_URL, USUARIOS_URL
from app.erros import RegraDeNegocio

usuarios = ClienteServico("Usuários", USUARIOS_URL)
inventario = ClienteServico("Inventário", INVENTARIO_URL)


def obter_ativo(ativo_id: int, token: str) -> dict:
    return inventario.obter(f"/ativos/{ativo_id}", token)


def obter_tecnico(usuario_id: int, token: str) -> dict:
    usuario = usuarios.obter(f"/usuarios/{usuario_id}", token)
    if usuario["perfil"] != "tecnico":
        raise RegraDeNegocio(f"Usuário {usuario_id} não é técnico.")
    return usuario
