# HelpDesk TI · microsserviços · Leticia

> 🎬 **Vídeo de demonstração:** [assistir no Google Drive](https://drive.google.com/drive/folders/1d0Mz0El0Cvmidu3ajKJ7ccwy_6G8D4dv?usp=drive_link). Professor, o vídeo tem uns 4 minutos e meio e mostra o sistema rodando, o que mudou do monólito pra cá, os testes e o código. A pasta tem também a legenda.

Sistema de chamados de TI transformado de [monólito](https://github.com/prof-filipecavalcante/helpdesk-ti)
em microsserviços, para a disciplina de **Arquitetura de Software** (Prof. Filipe Cavalcante).
O enunciado está em [DESAFIO.md](DESAFIO.md).

| Login | Painel | Detalhe e comentários | Inventário fora do ar |
|---|---|---|---|
| ![Login](docs/01-login.png) | ![Painel](docs/02-painel.png) | ![Detalhe](docs/03-detalhe.png) | ![Falha](docs/04-inventario-fora.png) |

## Arquitetura

```mermaid
flowchart TB
    Tela[Tela do HelpDesk] -->|porta 8000, a única publicada| GW[API Gateway]
    subgraph servicos[rede interna: servicos]
        GW --> SU[Usuários e login]
        GW --> SI[Inventário]
        GW --> SC[Chamados]
        GW --> SN[Notificações]
        SC -->|HTTP + token<br>timeout e disjuntor| SU
        SC -->|HTTP + token<br>timeout e disjuntor| SI
    end
    SU --> BU[(usuarios.db)]
    SI --> BI[(inventario.db)]
    SC --> BC[(chamados.db<br>+ caixa de saída)]
    SN --> BN[(notificacoes.db)]
    subgraph fila[rede interna: fila]
        R[[Redis Stream]]
    end
    SC -. ChamadoAberto<br>ChamadoAtribuido<br>ChamadoResolvido .-> R
    R -.-> SN
    SU -. limite de login .-> R
```

| Projeto | Responsabilidade | Banco |
|---|---|---|
| `gateway` | Porta de entrada, tela, `/saude` de todos, `/docs` único | não tem |
| `servicos/usuarios` | Cadastro, login e emissão do token | volume `dados_usuarios` |
| `servicos/inventario` | Equipamentos | volume `dados_inventario` |
| `servicos/chamados` | Chamados, SLA, comentários e publicação de eventos | volume `dados_chamados` |
| `servicos/notificacoes` | Consome eventos e grava os avisos | volume `dados_notificacoes` |

## Como rodar

Só precisa do Docker:

```bash
docker compose up --build
```

- Tela: http://localhost:8000
- Documentação da API: http://localhost:8000/docs
- Saúde dos serviços: http://localhost:8000/saude

O arquivo `.env` é opcional (copie de `.env.example`). Se `JWT_SEGREDO` não vier dele, o contêiner
`segredos` gera um valor aleatório na primeira vez, guarda em um volume e termina.

Contas de exemplo, todas com a senha **`Helpdesk2026`**:

| E-mail | Perfil |
|---|---|
| `carla@empresa.com`, `diego@empresa.com` | Técnico |
| `ana@empresa.com`, `bruno@empresa.com` | Solicitante |
| `admin@empresa.com` | Administrador |

## Testes

Cada serviço tem os seus e roda sozinho:

```bash
cd servicos/chamados        # ou usuarios, inventario, notificacoes, ../gateway
pip install -r requirements-dev.txt
pytest -q
```

São 112: Usuários 20, Inventário 16, Chamados 38, Notificações 19 e Gateway 19.
Com o sistema no ar, `python scripts/verificar.py --falhas` confere tudo pelo gateway e para e religa
Inventário, Notificações e Redis. O GitHub Actions executa as duas coisas a cada envio.

## O que mudou e o que melhorou

| Antes (monólito) | Agora |
|---|---|
| Chamada de função entre módulos | HTTP com **tempo limite total de 2 s**, nova tentativa e **disjuntor** |
| Um erro derruba tudo | Cada serviço cai sozinho; os outros continuam e a tela mostra qual caiu |
| Notificação gravada junto com o chamado | **Evento** em Redis Stream, com confirmação de leitura |
| Um banco com chaves estrangeiras | Um banco por serviço; a existência é conferida por HTTP |
| Limite de login em memória | **Redis**, com memória como reserva |
| Comentários só pela API | Comentários na tela, busca, filtros, barra de SLA e saúde ao vivo |

## Decisões

**Caixa de saída (outbox).** Gravar no banco e publicar na fila são duas operações: se a segunda falhasse,
o aviso se perderia. O evento é gravado na mesma transação do chamado e uma thread o envia depois.
Com a fila parada, os chamados continuam abrindo e a tela mostra quantos eventos esperam.

**Avisos sem repetição.** A entrega é "pelo menos uma vez", então um evento pode chegar repetido. Cada um
tem um id único no banco de Notificações, e o repetido é ignorado. Evento inválido vai para outra fila.

**Disjuntor.** Após 3 falhas seguidas, Chamados para de chamar o serviço por 10 s e responde 503 na hora.
Depois deixa uma chamada de teste passar e se recupera sozinho.

**Token conferido localmente.** Inventário, Chamados e Notificações validam a assinatura sem chamar Usuários.
Assim, se Usuários cair, quem já entrou continua trabalhando. O custo: uma conta desativada só perde o
acesso a esses três serviços quando o token vence, por isso a validade caiu de 60 para 30 minutos.

**Código repetido de propósito.** Conferência de token e configuração existem em cada serviço. Uma
biblioteca comum obrigaria a publicar todos juntos.

**SQLite por serviço.** Cada arquivo fica em um volume que só o seu contêiner monta. O endereço vem de
`DATABASE_URL`.

**Gateway sem regra de negócio.** Ele encaminha por lista de permissão e descarta cabeçalhos forjados (como
`X-Forwarded-For`). Cria um `X-Request-ID` por pedido, repassado aos serviços e registrado nos logs.

**Identidade visual.** Azul-marinho `#092D5E`/`#011C46` e âmbar `#FFAD19`, a paleta do Stock4event.

## O que ficou mais difícil

- A rede falha e demora: toda chamada precisa de tempo limite e plano B.
- A notificação chega instantes depois (consistência eventual).
- São mais peças para publicar e acompanhar.
- HS256 usa um segredo comum a todos. Em produção, o próximo passo seria RS256, em que só Usuários assina.

A segurança está detalhada em [SECURITY.md](SECURITY.md).
