"""Configurações lidas das variáveis de ambiente."""
import os
from pathlib import Path

NOME_SERVICO = "chamados"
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

# Outros serviços (no Docker, o nome do contêiner)
USUARIOS_URL = os.getenv("USUARIOS_URL", "http://127.0.0.1:8001")
INVENTARIO_URL = os.getenv("INVENTARIO_URL", "http://127.0.0.1:8002")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "2"))           # segundos, no total
DISJUNTOR_FALHAS = int(os.getenv("DISJUNTOR_FALHAS", "3"))     # falhas seguidas até abrir
DISJUNTOR_ESPERA = float(os.getenv("DISJUNTOR_ESPERA", "10"))  # segundos até testar de novo

# Vazio = sem Redis
REDIS_URL = os.getenv("REDIS_URL", "")
REDIS_SENHA = ler_segredo("REDIS_SENHA")

# Tamanho máximo do corpo de uma requisição (em bytes)
TAMANHO_MAXIMO_REQUISICAO = 64 * 1024

DOCS_ATIVA = os.getenv("DOCS", "1") == "1"
