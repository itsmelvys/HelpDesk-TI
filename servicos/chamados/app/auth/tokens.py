"""Conferência dos tokens JWT. Só o serviço de Usuários cria tokens."""
from dataclasses import dataclass, field

import jwt

from app.config import JWT_ALGORITMO, JWT_EMISSOR, JWT_SEGREDO

PERFIS = {"solicitante", "tecnico", "admin"}


class TokenInvalido(Exception):
    pass


@dataclass(frozen=True)
class Usuario:
    """Quem está logado, segundo o token assinado."""
    id: int
    perfil: str
    token: str = field(repr=False)  # repassado aos outros serviços; nunca vai para o log


def ler(token: str) -> Usuario:
    """Devolve o usuário do token, ou lança TokenInvalido."""
    try:
        dados = jwt.decode(
            token, JWT_SEGREDO, algorithms=[JWT_ALGORITMO], issuer=JWT_EMISSOR,
            options={"require": ["exp", "iat", "sub", "iss", "perfil"]},
        )
        usuario = Usuario(int(dados["sub"]), dados["perfil"], token)
    except (jwt.PyJWTError, ValueError) as erro:
        raise TokenInvalido() from erro
    if usuario.perfil not in PERFIS:
        raise TokenInvalido()
    return usuario
