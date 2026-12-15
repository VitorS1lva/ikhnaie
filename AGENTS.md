# AGENTS.md

Guia para quem altera o código do Ikhnaie, seja pessoa ou agente. O uso do programa está no [README.md](README.md).

## O que é

Daemon para Windows que ajuda a resolver problemas. Hoje ele monitora um filtro do Jira e mostra cada card novo em um popup. O monitoramento do Jira é a primeira função, não a única: novas fontes e ações virão.

## Comandos

```powershell
py -3 -m unittest              # testes (abre popups por um instante)
.\Ikhnaie.bat                  # executar
.\Ikhnaie.bat encerrar         # encerrar o daemon
py -3 tools/gerar_assets.py    # refazer as imagens (requer Pillow)
```

O daemon em execução não percebe mudanças no código: encerre e abra de novo.

## Arquitetura

São dois processos:

- **Daemon** (`pythonw`, sem janela): bandeja, Jira, popups e logs. Existe um por pasta do projeto.
- **Console** (`python` no Windows Terminal): mostra eventos e envia comandos. Pode ser fechado sem afetar o daemon.

```
Ikhnaie.bat ─> lancador ─┬─> daemon ── monitor do Jira ─> card ─> popup
                         │     │  └── bandeja
                         │     └───── logs/ (arquivo da sessão)
                         └─> console <── named pipe ──> daemon
```

| Arquivo | Responsabilidade |
| --- | --- |
| `ikhnaie/__main__.py` | Ponto de entrada e subcomandos |
| `ikhnaie/lancador.py` | Sobe o daemon e abre ou foca o console |
| `ikhnaie/daemon.py` | Liga as partes e executa os comandos do console |
| `ikhnaie/jira.py` | API do Jira, ciclo de consulta, estado e erros |
| `ikhnaie/card.py` | `Card` e conversão do Jira (inclusive ADF) para ele; sem rede e sem interface |
| `ikhnaie/popup.py` | Janelas dos cards, pilha e fila |
| `ikhnaie/bandeja.py` | Ícone e menu da bandeja (Win32 via `ctypes`) |
| `ikhnaie/console.py` | Cabeçalho, eventos e linha de comando |
| `ikhnaie/ipc.py` | Named pipe autenticado, com mensagens JSON |
| `ikhnaie/registro.py` | Log da sessão, nível TRACE e ocultação de tokens |
| `ikhnaie/config.py` | Leitura e validação do `config.toml` |
| `ikhnaie/caminhos.py` | Pastas e arquivos |
| `tools/gerar_assets.py` | Gera tudo em `assets/` a partir de `assets/origem/` |

### Threads do daemon

A thread principal é a única que pode tocar no Tk. As outras (`jira`, `bandeja`, `ipc-*`) usam `Daemon.na_principal(funcao)`.

## Regras

- **Sem dependências em tempo de execução.** Só a biblioteca padrão. O Pillow é usado apenas em `tools/`.
- **Nada pixelado.** O símbolo vem sempre do contorno vetorial. Não amplie PNGs: gere o tamanho necessário em `gerar_assets.py`.
- **Não edite `assets/` à mão**, exceto `assets/origem/`.
- **Nome do log:** `[LOG] Sessão DD-MM-AAAA_HH-MM-SS.log`, um por execução do daemon.
- **Segredos:** o token fica só no `config.toml`. Não o registre, não o envie pelo pipe e não o coloque em exemplos. `config.toml`, `data/` e `logs/` não são versionados.
- **Conteúdo do Jira não é confiável.** Remova caracteres de controle e só abra links aprovados por `url_segura`.
- **Nenhum card se perde em silêncio.** O estado só avança depois que o card é entregue, e um card que não pôde ser interpretado ainda gera popup.
- **O popup não rouba o foco** da janela em uso (`WS_EX_NOACTIVATE`).
- **O Ikhnaie só lê do Jira.** Qualquer escrita precisa de pedido explícito de quem usa.
- Código, comentários e textos em português. Comentários explicam o porquê, não o quê.
- Commits, branches e PRs não levam crédito a ferramentas de IA.

## Decisões que parecem estranhas

- **Consulta periódica em vez de webhook:** webhook exige administrador do Jira e um endereço público. O custo é um atraso de até `intervalo_segundos`.
- **Comparar ids em vez de usar `updated` ou `created`:** um card antigo pode entrar no filtro hoje (ao ser atribuído, por exemplo), e um card que já estava nele pode ser editado. Só a comparação do conjunto separa os dois casos.
- **Filtro vazio confere o acesso:** com token inválido, o Jira pode tratar a consulta como anônima e responder vazio em vez de erro.
- **Redirecionamentos bloqueados e só `.atlassian.net`:** o `urllib` repassaria o token ao destino.
- **Sixel no cabeçalho:** é como o Windows Terminal mostra imagens reais. Cada célula equivale a 10x20 pixels da imagem, por isso os `.six` trazem colunas e linhas no nome (`cabecalho-82x15.six`), de onde o console lê o tamanho. O console confirma o suporte (consulta DA1) antes de enviar a imagem.
- **Cabeçalho invertido:** o símbolo original é preto. No fundo escuro ele é desenhado em marfim. Na bandeja, a versão segue o tema da barra de tarefas.
- **Popup aberto fora da tela:** o Tk só calcula a quebra de linha de janelas já exibidas. O popup nasce fora da tela, é medido e então posicionado.
- **`os._exit` no console:** a thread principal fica presa em `getwch`, e essa é a única forma de fechar a janela quando o daemon encerra.

## Como estender

- **Novo comando:** adicione um `case` em `Daemon._comando`, a linha em `AJUDA` e a tabela do README.
- **Nova configuração:** campo em `Config`, leitura em `carregar`, `config.example.toml` e README. Um teste garante que o exemplo e os padrões são iguais.
- **Nova fonte de cards:** crie um módulo que entregue objetos `Card` a `Daemon._card_recebido`. Popup, log e console já funcionam com qualquer `Card`.

## Antes de concluir uma mudança

1. Rode `py -3 -m unittest`.
2. Abra pelo `Ikhnaie.bat`, digite `testar` e confira o popup e o cabeçalho.
3. Veja se o log da sessão não tem `ERROR` inesperado.
4. Atualize README e AGENTS.md se o comportamento mudou.
