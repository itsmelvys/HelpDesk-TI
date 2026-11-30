import os

os.environ["JWT_SEGREDO"] = "segredo-somente-para-testes-automatizados-0123456789"
os.environ["DATABASE_URL"] = "sqlite://"

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import config
from app.database import Base, get_db
from app.main import app

IDS = {"admin": (1, "admin"), "ana": (2, "solicitante"), "bia": (3, "solicitante"), "carla": (4, "tecnico")}


def criar_token(usuario_id, perfil, segredo=config.JWT_SEGREDO, algoritmo="HS256", minutos=5, emissor=config.JWT_EMISSOR):
    agora = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(usuario_id), "perfil": perfil, "iss": emissor, "iat": agora - timedelta(hours=1),
                       "exp": agora + timedelta(minutes=minutos)}, segredo, algorithm=algoritmo)


@pytest.fixture
def sessao(monkeypatch):
    """Banco novo, em memória, para cada teste."""
    monkeypatch.setenv("DADOS_EXEMPLO", "0")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Sessao = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def db_de_teste():
        with Sessao() as db:
            yield db

    app.dependency_overrides[get_db] = db_de_teste
    yield Sessao
    app.dependency_overrides.clear()


@pytest.fixture
def cliente(sessao):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def contas():
    return {nome: {"id": i, "headers": {"Authorization": f"Bearer {criar_token(i, perfil)}"}}
            for nome, (i, perfil) in IDS.items()}
