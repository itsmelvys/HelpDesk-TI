"""Configurações lidas das variáveis de ambiente."""
import os
from pathlib import Path

NOME_SERVICO = "usuarios"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///./{NOME_SERVICO}.db")


def ler_segredo(nome: str) -> str:
    """Lê o segredo da variável (.env) ou, se vazia, do arquivo indicado em <NOME>_ARQUIVO."""
    valor = os.getenv(nome, "")
    arquivo = os.getenv(f"{nome}_ARQUIVO", "")
    if not valor and arquivo and Path(arquivo).exists():
        valor = Path(arquivo).read_text().strip()
    return valor


# Todos os serviços precisam do MESMO segredo. Um valor aleatório por serviço
# recusaria todos os tokens, então sem segredo o serviço nem inicia.
JWT_SEGREDO = ler_segredo("JWT_SEGREDO")
if len(JWT_SEGREDO) < 32:
    raise RuntimeError("Defina JWT_SEGREDO com pelo menos 32 caracteres (veja .env.example).")

JWT_ALGORITMO = "HS256"
JWT_EMISSOR = "helpdesk-ti"
TOKEN_MINUTOS = int(os.getenv("TOKEN_MINUTOS") or "30")

# Proteção contra tentativas de adivinhar senhas
LOGIN_MAX_FALHAS = int(os.getenv("LOGIN_MAX_FALHAS", "5"))
LOGIN_JANELA_SEGUNDOS = int(os.getenv("LOGIN_JANELA_SEGUNDOS", "300"))

# Vazio = sem Redis
REDIS_URL = os.getenv("REDIS_URL", "")
REDIS_SENHA = ler_segredo("REDIS_SENHA")

# Tamanho máximo do corpo de uma requisição (em bytes)
TAMANHO_MAXIMO_REQUISICAO = 64 * 1024

DOCS_ATIVA = os.getenv("DOCS", "1") == "1"
