"""API Gateway: a única porta de entrada do HelpDesk.

Encaminha cada rota ao serviço certo, entrega a tela e mostra a saúde de todos.
O gateway não decide permissões: cada serviço confere o token por conta própria.
"""
import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, JSONResponse

from app.seguranca_http import CabecalhosDeSeguranca

log = logging.getLogger("uvicorn.error")
WEB = Path(__file__).parent / "web"
TAMANHO_MAXIMO = 64 * 1024
TIMEOUT = float(os.getenv("GATEWAY_TIMEOUT", "5"))
DOCS_ATIVA = os.getenv("DOCS", "1") == "1"

# nome -> (rótulo para o usuário, endereço interno)
SERVICOS = {
    "usuarios": ("Usuários", os.getenv("USUARIOS_URL", "http://127.0.0.1:8001")),
    "inventario": ("Inventário", os.getenv("INVENTARIO_URL", "http://127.0.0.1:8002")),
    "chamados": ("Chamados", os.getenv("CHAMADOS_URL", "http://127.0.0.1:8003")),
    "notificacoes": ("Notificações", os.getenv("NOTIFICACOES_URL", "http://127.0.0.1:8004")),
}
# Só estas rotas saem do gateway. /saude e /openapi.json dos serviços não ficam expostos.
ROTAS = {"auth": "usuarios", "usuarios": "usuarios", "ativos": "inventario",
         "chamados": "chamados", "notificacoes": "notificacoes"}
# Listas de permissão: cabeçalhos como X-Forwarded-For enviados pelo cliente são descartados
CABECALHOS_IDA = ("authorization", "content-type", "accept")
CABECALHOS_VOLTA = ("content-type", "www-authenticate")


def criar_cliente() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT, trust_env=False, follow_redirects=False)


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    app.state.http = criar_cliente()
    yield
    await app.state.http.aclose()


app = FastAPI(title="HelpDesk TI", version="3.0.0", lifespan=ciclo_de_vida, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CabecalhosDeSeguranca)


# ---------- saúde ----------

async def consultar_saude(nome: str) -> dict:
    inicio = time.perf_counter()
    try:
        r = await app.state.http.get(SERVICOS[nome][1] + "/saude", timeout=2)
        r.raise_for_status()
        dados = r.json()
    except (httpx.HTTPError, ValueError):
        return {"no_ar": False}
    extras = {k: dados[k] for k in ("eventos_pendentes", "disjuntores_abertos") if k in dados}
    return {"no_ar": True, "ms": round((time.perf_counter() - inicio) * 1000), **extras}


@app.get("/saude")
async def saude():
    resultados = await asyncio.gather(*(consultar_saude(nome) for nome in SERVICOS))
    servicos = {nome: {"rotulo": SERVICOS[nome][0], **r} for nome, r in zip(SERVICOS, resultados)}
    return {"status": "ok" if all(s["no_ar"] for s in servicos.values()) else "parcial", "servicos": servicos}


# ---------- documentação única (junta o openapi.json de cada serviço) ----------

if DOCS_ATIVA:
    @app.get("/openapi.json")
    async def openapi():
        async def ler(nome):
            try:
                return (await app.state.http.get(SERVICOS[nome][1] + "/openapi.json", timeout=2)).json()
            except (httpx.HTTPError, ValueError):
                return {}
        junto = {"openapi": "3.1.0", "info": {"title": "HelpDesk TI (microsserviços)", "version": "3.0.0"},
                 "paths": {}, "components": {}}
        for doc in await asyncio.gather(*(ler(nome) for nome in SERVICOS)):
            junto["paths"].update(doc.get("paths", {}))
            for parte, itens in doc.get("components", {}).items():
                junto["components"].setdefault(parte, {}).update(itens)
        return junto

    @app.get("/docs")
    async def docs():
        return get_swagger_ui_html(openapi_url="/openapi.json", title="HelpDesk TI · API")


# ---------- tela ----------

@app.get("/")
async def tela_inicial():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/app.js")
async def script():
    return FileResponse(WEB / "app.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/estilo.css")
async def estilo():
    return FileResponse(WEB / "estilo.css", media_type="text/css", headers={"Cache-Control": "no-cache"})


# ---------- encaminhamento ----------

def erro(status: int, mensagem: str, id_req: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": mensagem}, headers={"X-Request-ID": id_req})


@app.api_route("/{caminho:path}", methods=["GET", "POST", "PATCH", "PUT", "DELETE"])
async def encaminhar(caminho: str, request: Request):
    id_req = uuid4().hex[:12]
    partes = caminho.split("/")
    nome = ROTAS.get(partes[0])
    if nome is None or ".." in partes or "." in partes:
        return erro(404, "Rota não encontrada.", id_req)

    # Conta os bytes de verdade: um envio em pedaços (chunked) não informa o tamanho antes
    corpo = bytearray()
    async for pedaco in request.stream():
        corpo += pedaco
        if len(corpo) > TAMANHO_MAXIMO:
            return erro(413, "Requisição grande demais.", id_req)

    rotulo, base = SERVICOS[nome]
    cabecalhos = {c: request.headers[c] for c in CABECALHOS_IDA if c in request.headers}
    cabecalhos["X-Request-ID"] = id_req
    cabecalhos["X-Forwarded-For"] = request.client.host if request.client else "-"
    inicio = time.perf_counter()
    url = httpx.URL(base).copy_with(raw_path=request.scope["raw_path"] + (
        b"?" + request.scope["query_string"] if request.scope["query_string"] else b""))
    try:
        r = await app.state.http.request(request.method, url, headers=cabecalhos, content=bytes(corpo))
    except httpx.ConnectError:
        r = None
        falha = erro(503, f"O serviço de {rotulo} está fora do ar. Tente de novo em instantes.", id_req)
    except httpx.TimeoutException:
        r = None
        falha = erro(503, f"O serviço de {rotulo} não respondeu a tempo. Tente de novo em instantes.", id_req)
    except httpx.HTTPError:
        r = None
        falha = erro(502, f"O serviço de {rotulo} interrompeu a resposta.", id_req)
    ms = round((time.perf_counter() - inicio) * 1000)
    # repr() no caminho: impede que quebras de linha forjem linhas de log
    log.info("[%s] %s %r -> %s %s %sms", id_req, request.method, request.url.path, nome, r.status_code if r else falha.status_code, ms)
    if r is None:
        return falha
    return Response(r.content, r.status_code,
                    headers={**{c: r.headers[c] for c in CABECALHOS_VOLTA if c in r.headers}, "X-Request-ID": id_req})
