"""Confere o sistema inteiro pelo gateway, usando só a biblioteca padrão.

    python scripts/verificar.py            # fluxo completo e segurança
    python scripts/verificar.py --falhas   # também para e religa contêineres
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
SENHA = "Helpdesk2026"
sys.stdout.reconfigure(encoding="utf-8")


def req(metodo, rota, corpo=None, token=None):
    cab = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    r = urllib.request.Request(BASE + rota, method=metodo, headers=cab,
                               data=json.dumps(corpo).encode() if corpo is not None else None)
    try:
        with urllib.request.urlopen(r, timeout=15) as resposta:
            return resposta.status, json.load(resposta)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def conferir(descricao, ok):
    print(("  ok     " if ok else "  FALHOU ") + descricao)
    if not ok:
        sys.exit(1)


def esperar(condicao, segundos=40):
    fim = time.time() + segundos
    while time.time() < fim:
        try:
            if condicao():
                return True
        except (OSError, ValueError, KeyError, TypeError):  # ainda voltando
            pass
        time.sleep(0.5)
    return False


def no_ar(nome):
    return req("GET", "/saude")[1]["servicos"][nome]["no_ar"]


def entrar(nome):
    s, r = req("POST", "/auth/login", {"email": f"{nome}@empresa.com", "senha": SENHA})
    conferir(f"login de {nome}", s == 200)
    return r["access_token"], r["usuario"]["id"]


def novo(token, titulo="Verificação automática", ativo=None):
    return req("POST", "/chamados", {"titulo": titulo, "descricao": "Teste", "prioridade": "alta", "ativo_id": ativo}, token)


def avisou(token, tipo, cid):
    return lambda: any(a["tipo"] == tipo and f"#{cid} " in a["mensagem"] for a in req("GET", "/notificacoes", token=token)[1])


def compose(*args):
    subprocess.run(["docker", "compose", *args], check=True, capture_output=True)


print("Saúde")
conferir("todos os serviços no ar", esperar(lambda: req("GET", "/saude")[1]["status"] == "ok", 90))
ana, _ = entrar("ana")
bruno, _ = entrar("bruno")
carla, carla_id = entrar("carla")

print("Fluxo completo")
s, c = novo(ana, ativo=1)
cid = c.get("id")
conferir("Ana abre um chamado com equipamento", s == 201 and c["status"] == "aberto")
conferir("equipamento inexistente: 404", novo(ana, ativo=999)[0] == 404)
conferir("Carla atribui a si mesma", req("PATCH", f"/chamados/{cid}/atribuir", {"tecnico_id": carla_id}, carla)[1].get("status") == "em_atendimento")
conferir("atribuir a quem não é técnico: 422", req("PATCH", f"/chamados/{cid}/atribuir", {"tecnico_id": 2}, carla)[0] == 422)
conferir("Carla comenta", req("POST", f"/chamados/{cid}/comentarios", {"texto": "Verificando."}, carla)[0] == 201)
conferir("transição inválida: 422", req("PATCH", f"/chamados/{cid}/status", {"status": "fechado"}, carla)[0] == 422)
conferir("Carla resolve", req("PATCH", f"/chamados/{cid}/status", {"status": "resolvido"}, carla)[0] == 200)
conferir("Ana fecha", req("PATCH", f"/chamados/{cid}/status", {"status": "fechado"}, ana)[1].get("status") == "fechado")
conferir("painel responde", "por_status" in req("GET", "/chamados/painel", token=carla)[1])
for quem, tipo in ((ana, "ChamadoAberto"), (carla, "ChamadoAtribuido"), (ana, "ChamadoResolvido")):
    conferir(f"evento {tipo} virou notificação", esperar(avisou(quem, tipo, cid)))

print("Segurança")
for rota in ("/usuarios", "/ativos", "/chamados", "/notificacoes", "/auth/eu"):
    conferir(f"GET {rota} sem token: 401", req("GET", rota)[0] == 401)
conferir("token falso: 401", req("GET", "/chamados", token="a.b.c")[0] == 401)
conferir("Bruno não vê o chamado da Ana: 404", req("GET", f"/chamados/{cid}", token=bruno)[0] == 404)
conferir("Ana não cadastra equipamento: 403", req("POST", "/ativos", {"patrimonio": "PAT-X", "tipo": "outro", "descricao": "xx", "setor": "TI"}, ana)[0] == 403)
conferir("Ana não cadastra usuário: 403", req("POST", "/usuarios", {"nome": "Eva", "email": "eva@x.com", "perfil": "admin", "senha": "Forte1234"}, ana)[0] == 403)

if "--falhas" in sys.argv:
    print("Inventário parado")
    compose("stop", "inventario")
    inicio = time.time()
    s, r = novo(ana, ativo=1)
    conferir(f"abrir com equipamento: 503 em {time.time() - inicio:.1f}s ({r.get('detail')})", s == 503 and time.time() - inicio < 5)
    conferir("chamados e usuários continuam no ar", req("GET", "/chamados", token=ana)[0] == req("GET", "/usuarios", token=ana)[0] == 200)
    conferir("abrir sem equipamento funciona", novo(ana)[0] == 201)
    conferir("/saude mostra o Inventário fora", not no_ar("inventario"))
    compose("start", "inventario")
    conferir("Inventário volta e o sistema se recupera sozinho", esperar(lambda: novo(ana, ativo=1)[0] == 201))

    for servico in ("notificacoes", "redis"):
        print(f"{servico} parado")
        compose("stop", servico)
        s, c = novo(ana, f"Aberto com {servico} parado")
        conferir("chamado é aberto do mesmo jeito", s == 201)
        compose("start", servico)
        conferir("a notificação chega quando ele volta", esperar(avisou(ana, "ChamadoAberto", c["id"])))

print("\nTudo certo.")
