"""Serviço de Chamados: abrir, atribuir, acompanhar e resolver."""
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clientes, dados_exemplo, eventos
from app.config import DOCS_ATIVA, NOME_SERVICO
from app.database import Base, SessionLocal, engine, get_db
from app.erros import NaoEncontrado, RegraDeNegocio, SemPermissao, ServicoIndisponivel
from app.seguranca_http import CabecalhosDeSeguranca
from app.chamados.rotas import router as chamados_router


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    Base.metadata.create_all(engine)
    if os.getenv("DADOS_EXEMPLO", "1") == "1":
        with SessionLocal() as db:
            dados_exemplo.carregar(db)
    publicador = eventos.Publicador()
    publicador.iniciar()
    yield
    publicador.parar()


# O /docs fica no gateway, que junta o openapi.json de todos os serviços
app = FastAPI(title="HelpDesk TI · Chamados", version="3.0.0", lifespan=ciclo_de_vida,
              docs_url=None, redoc_url=None, openapi_url="/openapi.json" if DOCS_ATIVA else None)
app.add_middleware(CabecalhosDeSeguranca)
app.include_router(chamados_router)

STATUS_DO_ERRO = {NaoEncontrado: 404, RegraDeNegocio: 422, SemPermissao: 403, ServicoIndisponivel: 503}


def tratar_erro(request: Request, erro: Exception):
    return JSONResponse(status_code=STATUS_DO_ERRO[type(erro)], content={"detail": str(erro)})


for tipo in STATUS_DO_ERRO:
    app.add_exception_handler(tipo, tratar_erro)


@app.exception_handler(IntegrityError)
def tratar_conflito(request: Request, erro: IntegrityError):
    # Não expõe detalhes do banco na resposta
    return JSONResponse(status_code=409, content={"detail": "O registro conflita com outro já existente."})


@app.get("/saude", include_in_schema=False)
def saude(db: Session = Depends(get_db)):
    return {
        "servico": NOME_SERVICO, "status": "ok",
        "eventos_pendentes": eventos.pendentes(db),
        "disjuntores_abertos": [c.nome for c in (clientes.usuarios, clientes.inventario) if c.disjuntor.recusando],
    }
