# AGENTS.md

Guia para quem altera o código do Ikhnaie, seja pessoa ou agente. O uso do programa está no [README.md](README.md).

## O que é

Daemon para Windows que ajuda a resolver problemas. Hoje ele monitora boards do Jira, mostra cada card novo em um popup e permite atrelá-lo a quem usa ou resolvê-lo com o Claude Code. O monitoramento do Jira é a primeira função, não a única: novas fontes e ações virão.

## Comandos

```powershell
py -3 -m unittest              # testes (abre popups por um instante)
.\Ikhnaie.bat                  # executar
.\Ikhnaie.bat encerrar         # encerrar o daemon
py -3 tools/gerar_assets.py    # refazer as imagens (requer Pillow)
```

O daemon em execução percebe mudanças no `.env` (`config.Vigia`), mas não no código. Ao abrir o `Ikhnaie.bat` ou o console, um daemon com código diferente do que está no disco é trocado sozinho (`lancador.conectar`).

## Arquitetura

São dois processos, mais um por card em resolução:

- **Daemon** (`pythonw`, sem janela): bandeja, Jira, popups e logs. Existe um por pasta do projeto.
- **Console** (`python` no Windows Terminal): mostra eventos e envia comandos. Pode ser fechado sem afetar o daemon.

```
Ikhnaie.bat ─> lancador ─┬─> daemon ── monitor ─> card ─> popup
                         │     │  └── bandeja
                         │     └───── logs/ (arquivo da sessão)
                         └─> console <── named pipe ──> daemon
```

| Arquivo | Responsabilidade |
| --- | --- |
| `ikhnaie/__main__.py` | Ponto de entrada e subcomandos |
| `ikhnaie/lancador.py` | Sobe o daemon e abre ou foca o console |
| `ikhnaie/daemon.py` | Liga as partes e executa os pedidos do console |
| `ikhnaie/jira.py` | API do Jira: boards, busca, atribuição e erros |
| `ikhnaie/monitor.py` | Ciclo de consulta, cards novos, lembretes e estado salvo |
| `ikhnaie/card.py` | `Card` e conversão do Jira (inclusive ADF) para ele; sem rede e sem interface |
| `ikhnaie/popup.py` | Janelas dos cards, ações, contador, pilha e fila |
| `ikhnaie/central.py` | Central de notificações do Windows: guardar, retirar e registro |
| `ikhnaie/atalho.py` | Cria o atalho `Ikhnaie.lnk`, com o ícone |
| `abrir.pyw` | Recebe o clique na notificação (`ikhnaie:ID`) |
| `ikhnaie/resolver.py` | Janela que resolve um card: plano, aprovação, execução e envio |
| `ikhnaie/claude.py` | Chama o Claude Code restrito e lê as respostas |
| `ikhnaie/repositorios.py` | Git: atualização, cópias de trabalho, push, merge e PR |
| `ikhnaie/navegador.py` | Abre links no Chrome ou no navegador padrão |
| `ikhnaie/bandeja.py` | Ícone e menu da bandeja (Win32 via `ctypes`) |
| `ikhnaie/console.py` | Cabeçalho, desenho e navegação dos menus |
| `ikhnaie/janela.py` | Ícone e grupo da janela do terminal na barra de tarefas; foco |
| `ikhnaie/telas.py` | Conteúdo de cada menu; sem terminal e sem rede |
| `ikhnaie/ipc.py` | Named pipe autenticado, com mensagens JSON |
| `ikhnaie/registro.py` | Log da sessão, nível TRACE e ocultação de tokens |
| `ikhnaie/config.py` | Leitura e validação do `.env` |
| `ikhnaie/caminhos.py` | Pastas e arquivos |
| `tools/gerar_assets.py` | Gera tudo em `assets/` a partir de `assets/origem/` |

### Threads do daemon

A thread principal é a única que pode tocar no Tk. As outras (`bandeja`, `ipc-*`, `atrelar` e a do monitor) usam `Daemon.na_principal(funcao)`.

## Regras

- **Sem dependências em tempo de execução.** Só a biblioteca padrão. O Pillow é usado apenas em `tools/`.
- **Nada pixelado.** O símbolo vem sempre do contorno vetorial. Não amplie PNGs: gere o tamanho necessário em `gerar_assets.py`.
- **Não edite `assets/` à mão**, exceto `assets/origem/`.
- **Nome do log:** `[LOG] Sessão DD-MM-AAAA_HH-MM-SS.log`, um por execução do daemon.
- **Segredos:** o token fica só no `.env`. Não o registre, não o envie pelo pipe e não o coloque em exemplos. `.env`, `data/` e `logs/` não são versionados. O repositório é público: nada de nomes da empresa ou de colegas em código, testes e documentos.
- **Conteúdo do Jira não é confiável.** Remova caracteres de controle e só abra links por `navegador.abrir`, que recusa o que não for página.
- **Nenhum card se perde em silêncio.** O estado só avança depois que o card é entregue, e um card que não pôde ser interpretado ainda gera popup. A exceção é o board com `BOARD_n_ALERTA=não`, que quem usa escolheu ver só no console.
- **O popup não rouba o foco** da janela em uso (`WS_EX_NOACTIVATE`).
- **A única escrita no Jira é atribuir o card a quem usa**, e só após o clique em "Atrelar a mim". Ela confere o responsável antes e não tira o card de outra pessoa. Qualquer nova escrita precisa de pedido explícito.
- **O Claude roda restrito** (`--restricted`, sem terminal, internet ou MCP), porque o texto do card é de terceiros. Não acrescente ferramentas sem rever esse risco. O card vai pela entrada padrão, nunca como argumento.
- **Contexto não é card:** o que quem usa escreve na janela vai fora das marcas `<card>`, porque é confiável. Nunca misture os dois.
- **Aprovação antes de agir:** o Claude só edita depois do plano aprovado, e push e merge pedem confirmação. Commit, push e merge são feitos pelo Ikhnaie, não pelo Claude.
- **As pastas de quem usa não são alteradas**, exceto por pull sem conflito em pasta limpa. O trabalho fica em `git worktree`. Nunca force push, e branches protegidas só por PR.
- **Uso pela assinatura:** chaves de API são retiradas do ambiente do Claude.
- **O console só manda ids.** Endereços e dados do card vêm do que o daemon já conhece.
- Código, comentários e textos em português. Comentários explicam o porquê, não o quê.
- Commits, branches e PRs não levam crédito a ferramentas de IA.

## Decisões que parecem estranhas

- **Consulta periódica em vez de webhook:** webhook exige administrador do Jira e um endereço público. O custo é um atraso de até `intervalo_segundos`.
- **Comparar ids em vez de usar `updated` ou `created`:** um card antigo pode entrar no filtro hoje (ao ser atribuído, por exemplo), e um card que já estava nele pode ser editado. Só a comparação do conjunto separa os dois casos.
- **Lista vazia confere o acesso:** com token inválido, o Jira pode tratar a consulta como anônima e responder vazio em vez de erro.
- **Redirecionamentos bloqueados e só `.atlassian.net`:** o `urllib` repassaria o token ao destino.
- **Sixel no cabeçalho:** é como o Windows Terminal mostra imagens reais. Cada célula equivale a 10x20 pixels da imagem, por isso os `.six` trazem colunas e linhas no nome (`cabecalho-78x15.six`), de onde o console lê o tamanho. O console confirma o suporte (consulta DA1) antes de enviar a imagem.
- **Cabeçalho invertido:** o símbolo original é preto. No fundo escuro ele é desenhado em marfim. Na bandeja, a versão segue o tema da barra de tarefas.
- **Popup aberto fora da tela:** o Tk só calcula a quebra de linha de janelas já exibidas. O popup nasce fora da tela, é medido e então posicionado.
- **Saída forçada do daemon:** em raras ocasiões o `mainloop` do Tk demorou a atender o pedido de encerrar. A causa não foi encontrada. Depois de 5 s o daemon sai à força e registra no log onde estava.
- **Central de notificações pelo PowerShell:** a API é WinRT, que a biblioteca padrão não alcança. O script é fixo e o conteúdo vai pela entrada padrão. O clique chega por um endereço (`ikhnaie:ID`) porque receber direto exigiria um servidor COM. Como qualquer página pode abrir esse endereço, ele só mostra o popup e nunca age no card.
- **Atalho criado pelo daemon:** o Windows não permite trocar o ícone de um `.bat`, só o de um atalho. O `Ikhnaie.lnk` guarda caminhos completos, por isso não é versionado e é refeito se o projeto mudar de pasta.
- **Identidade da janela:** a janela é do Windows Terminal, que mostraria o próprio ícone na barra. `janela.py` define nela o ícone e o `AppUserModelID`, o que o Windows aceita vindo de outro processo. Ela vale para a janela inteira, por isso o Ikhnaie sempre abre uma nova.
- **Resolver em processo próprio:** a janela do Claude (`ikhnaie resolver ID`) não depende do daemon, que pode ser encerrado no meio. Ela só pede ao daemon que registre no log (`registrar`).
- **Plano e execução são conversas separadas:** a execução roda em outra pasta, e o Claude Code guarda as conversas por pasta. O plano aprovado vai no pedido.

## Como estender

- **Novo comando:** adicione um `case` em `Daemon._executar_pedido` e uma `Opcao("...", "pedir:<comando>")` em `telas.py`.
- **Nova configuração:** campo em `Config`, leitura em `carregar`, `.env.example` e README. Um teste garante que o exemplo e os padrões são iguais.
- **Nova fonte de cards:** crie um módulo que entregue objetos `Card` a `Daemon._avisar`. O popup funciona com qualquer `Card`; `acoes=True` liga os botões do Jira e o contador.

## Antes de concluir uma mudança

1. Rode `py -3 -m unittest`.
2. Abra pelo `Ikhnaie.bat`, escolha **Opções > Testar popup** e confira o popup e o cabeçalho.
3. Veja se o log da sessão não tem `ERROR` inesperado.
4. Atualize README e AGENTS.md se o comportamento mudou.
