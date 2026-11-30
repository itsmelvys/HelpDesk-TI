"""Serviço de Notificações: transforma eventos em avisos."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.consumidor import Consumidor
from app.config import DOCS_ATIVA, NOME_SERVICO
from app.database import Base, engine
from app.erros import NaoEncontrado, RegraDeNegocio, SemPermissao
from app.seguranca_http import CabecalhosDeSeguranca
from app.notificacoes.rotas import router as notificacoes_router


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    Base.metadata.create_all(engine)
    consumidor = Consumidor()
    consumidor.iniciar()
    yield
    consumidor.parar()


# O /docs fica no gateway, que junta o openapi.json de todos os serviços
app = FastAPI(title="HelpDesk TI · Notificações", version="3.0.0", lifespan=ciclo_de_vida,
              docs_url=None, redoc_url=None, openapi_url="/openapi.json" if DOCS_ATIVA else None)
app.add_middleware(CabecalhosDeSeguranca)
app.include_router(notificacoes_router)

STATUS_DO_ERRO = {NaoEncontrado: 404, RegraDeNegocio: 422, SemPermissao: 403}


def tratar_erro(request: Request, erro: Exception):
    return JSONResponse(status_code=STATUS_DO_ERRO[type(erro)], content={"detail": str(erro)})


for tipo in STATUS_DO_ERRO:
    app.add_exception_handler(tipo, tratar_erro)


@app.exception_handler(IntegrityError)
def tratar_conflito(request: Request, erro: IntegrityError):
    # Não expõe detalhes do banco na resposta
    return JSONResponse(status_code=409, content={"detail": "O registro conflita com outro já existente."})


@app.get("/saude", include_in_schema=False)
def saude():
    return {"servico": NOME_SERVICO, "status": "ok"}
