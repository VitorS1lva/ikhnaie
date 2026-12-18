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

O daemon em execução percebe mudanças no `.env` (`config.Vigia`), mas não no código. Ao abrir o `Ikhnaie.bat`, um daemon com código diferente do que está no disco é trocado sozinho (`lancador.py`), menos se o Claude estiver trabalhando.

## Arquitetura

Um processo só, o **daemon** (`pythonw`, sem janela), um por pasta do projeto: bandeja, Jira, popups, logs, conversas com o Claude e o servidor da janela. A **janela** é nativa, com a interface desenhada pelo WebView2, e pode ser fechada sem afetar o daemon.

```
Ikhnaie.bat ─> lancador ─> daemon ─┬─ monitor ─> card ─> popup
                 (named pipe)      ├─ bandeja
                                   ├─ conversas ─> resolver ─> Claude Code e git
                                   ├─ servidor (127.0.0.1) <──> janela (ui/)
                                   ├─ historico ─> data/historico.db
                                   └─ logs/ (arquivo da sessão)
```

| Arquivo | Responsabilidade |
| --- | --- |
| `ikhnaie/__main__.py` | Ponto de entrada e subcomandos |
| `ikhnaie/lancador.py` | Sobe, troca e encerra o daemon; abre o Claude no terminal |
| `ikhnaie/daemon.py` | Liga as partes e executa os pedidos da janela |
| `ikhnaie/jira.py` | API do Jira: boards, busca, leitura e alteração de cards, e erros |
| `ikhnaie/monitor.py` | Ciclo de consulta, cards novos, lembretes e estado salvo |
| `ikhnaie/card.py` | `Card` e conversão do Jira (inclusive ADF) para ele; sem rede e sem interface |
| `ikhnaie/ficha.py` | O card completo: campos editáveis, comentários, movimentos e conversão para o formato do Jira; sem rede |
| `ikhnaie/rede.py` | Pedidos HTTP aos serviços do `.env`: só https, sem redirecionar e com erros sem endereços |
| `ikhnaie/concessao.py` | Entra em um site e envia um formulário, ambos descritos no `.env` |
| `ikhnaie/popup.py` | Janelas dos cards, ações, contador, pilha e fila; `Moldura`, a base das janelas em Tk |
| `ikhnaie/notificacoes.py` | Notificações de quem usa: agenda, horários vencidos, adiamento e gravação; sem interface |
| `ikhnaie/alerta.py` | Alerta das notificações, no meio da tela, um por vez |
| `ikhnaie/central.py` | Central de notificações do Windows: guardar, retirar e registro |
| `ikhnaie/atalho.py` | Cria o atalho `Ikhnaie.lnk`, com o ícone e sem console, e corrige as cópias dele |
| `ikhnaie/inicializacao.py` | Liga e desliga o início junto com o Windows |
| `abrir.pyw` | Abre o programa sem console, pelo atalho; recebe o clique na notificação (`ikhnaie:ID`) e o início com o Windows |
| `ikhnaie/servidor.py` | Servidor local da janela: arquivos, pedidos (`POST /pedir`) e eventos (SSE) |
| `ikhnaie/ui/` | A interface: HTML, CSS e JavaScript, sem bibliotecas |
| `ikhnaie/tema.py` | Tema escolhido e cores dos popups |
| `ikhnaie/historico.py` | Banco SQLite com os eventos de todas as sessões: gravação, pesquisa e limpeza |
| `ikhnaie/conversa.py` | Mensagens, perguntas pendentes e histórico de cada card |
| `ikhnaie/resolver.py` | Fluxo que resolve um card: plano, aprovação, execução e envio |
| `ikhnaie/pedidos.py` | Textos enviados ao Claude e formato do plano |
| `ikhnaie/claude.py` | Chama o Claude Code restrito e lê as respostas |
| `ikhnaie/repositorios.py` | Git: atualização, cópias de trabalho, push, merge e PR |
| `ikhnaie/navegador.py` | Abre links no Chrome ou no navegador padrão |
| `ikhnaie/bandeja.py` | Ícone e menu da bandeja (Win32 via `ctypes`) |
| `ikhnaie/janela.py` | Janela nativa com WebView2: barra de título, ícone, posição, foco e seletor de pastas |
| `ikhnaie/ipc.py` | Named pipe autenticado para recados de outros processos (abrir, encerrar) |
| `ikhnaie/registro.py` | Log da sessão, nível TRACE e ocultação de tokens |
| `ikhnaie/config.py` | Leitura e validação do `.env` |
| `ikhnaie/caminhos.py` | Pastas e arquivos |
| `tools/gerar_assets.py` | Gera tudo em `assets/` a partir de `assets/origem/` |

### Threads do daemon

A thread principal é a única que pode tocar no Tk. As outras (`bandeja`, `ipc-*`, `servidor`, `janela`, `atrelar`, `conversa-*` e a do monitor) usam `Daemon.na_principal(funcao)`. Cada card em resolução tem a sua thread `conversa-*`, que fica parada em `Conversa.perguntar` enquanto espera quem usa.

## Regras

- **Sem dependências em tempo de execução.** Só a biblioteca padrão. O Pillow é usado apenas em `tools/`.
- **Nada pixelado.** O símbolo vem sempre do contorno vetorial. Não amplie PNGs: gere o tamanho necessário em `gerar_assets.py`.
- **Não edite `assets/` à mão**, exceto `assets/origem/`. As telas do README (`assets/telas/`) são fotos da janela com dados fictícios: nunca use cards de verdade.
- **Nome do log:** `[LOG] Sessão DD-MM-AAAA_HH-MM-SS.log`, um por execução do daemon.
- **Segredos:** o token fica só no `.env`. Não o registre, não o envie pelo pipe e não o coloque em exemplos. `.env`, `data/` e `logs/` não são versionados. O repositório é público: nada de nomes da empresa ou de colegas em código, testes e documentos.
- **Serviços da empresa só existem no `.env`.** Endereço, caminho, nome de campo e formulário de `concessao.py` nunca entram em código, testes, exemplos, documentos ou mensagens de commit. O que for novo vira configuração, e os testes usam nomes inventados.
- **Escritas nesses serviços não se repetem sozinhas,** pelo mesmo motivo das do Jira, e nunca são testadas no serviço de verdade.
- **Conteúdo do Jira não é confiável.** Na interface ele entra só como texto, nunca como HTML (`innerHTML` é proibido por teste). Remova caracteres de controle e só abra links por `navegador.abrir`, que recusa o que não for página.
- **Nenhum card se perde em silêncio.** O estado só avança depois que o card é entregue, e um card que não pôde ser interpretado ainda gera popup. A exceção é o board com `BOARD_n_ALERTA=não`, que quem usa escolheu ver só na janela. Nas colunas de `BOARD_n_RESPOSTAS`, o único aviso é o da resposta, com ou sem alerta no board.
- **O popup não rouba o foco** da janela em uso (`WS_EX_NOACTIVATE`).
- **O Jira só é alterado por uma ação explícita de quem usa:** atrelar, editar um campo, comentar ou mover. O Claude nunca escreve no Jira, e nada é gravado por conta própria. Qualquer novo tipo de escrita precisa de pedido explícito.
  - "Atrelar a mim" não tira o card de outra pessoa. Trocar o responsável no card aberto pode, porque ali quem usa vê o nome e escolhe.
  - `Api.editar` recebe o valor que estava na janela e recusa a gravação se o do Jira for outro.
  - Não repita uma escrita sozinho quando o Jira não responder: ela pode ter sido feita, e o comentário sairia em dobro.
  - Nunca teste escritas no Jira de verdade: use um servidor simulado.
- **O Claude roda restrito** (`--restricted`, sem terminal, internet ou MCP), porque o texto do card é de terceiros. Não acrescente ferramentas sem rever esse risco. O card vai pela entrada padrão, nunca como argumento.
- **Contexto não é card:** o que quem usa escreve na janela vai fora das marcas `<card>`, porque é confiável. Nunca misture os dois.
- **Aprovação antes de agir:** o Claude só edita depois do plano aprovado, e push e merge pedem confirmação. Commit, push e merge são feitos pelo Ikhnaie, não pelo Claude.
- **As pastas de quem usa não são alteradas**, exceto por pull sem conflito em pasta limpa. O trabalho fica em `git worktree`. Nunca force push, e branches protegidas só por PR.
- **Uso pela assinatura:** chaves de API são retiradas do ambiente do Claude.
- **O servidor só atende a janela.** Qualquer página aberta no navegador alcança `127.0.0.1`. Por isso há código de entrada de uso único, cookie, conferência de `Host` e `Origin` e política que bloqueia tudo de fora. Não afrouxe nenhum deles, nem use scripts ou estilos dentro do HTML.
- **Duas paletas:** claro é branco e `#011586`; escuro é preto e branco. Outras cores, só para erro, sucesso e diferenças de código. Mude `tema.py` e `ui/estilo.css` juntos.
- **Cores com significado:** dono e prioridade saem de `card.py` (`cor_do_dono`, `cor_da_prioridade`), e a cor do board, do `.env`. A janela e o popup só desenham.
- **O histórico sai do log.** Todo evento `INFO` ou mais grave aparece nele. Use `extra=registro.no_historico(...)` para ligar o evento a um card, e `DEBUG` para o que não interessa a quem usa. `LOG_NIVEL` só afeta o arquivo.
- **Pastas de contexto são só para leitura.** Elas são negadas para `Edit` e `Write`, e o caminho vem do seletor do Windows. Caminhos com caracteres especiais nas regras do Claude Code são recusados, porque a proteção poderia falhar.
- **Imagens são conferidas pelo conteúdo** (PNG ou JPEG), e nunca pelo que a janela diz.
- **A janela só manda ids.** Endereços e dados do card vêm do que o daemon já conhece.
- Código, comentários e textos em português. Comentários explicam o porquê, não o quê.
- Commits, branches e PRs não levam crédito a ferramentas de IA.

## Decisões que parecem estranhas

- **Consulta periódica em vez de webhook:** webhook exige administrador do Jira e um endereço público. O custo é um atraso de até `intervalo_segundos`.
- **Comparar ids em vez de usar `updated` ou `created`:** um card antigo pode entrar no filtro hoje (ao ser atribuído, por exemplo), e um card que já estava nele pode ser editado. Só a comparação do conjunto separa os dois casos.
- **Campos achados pelo nome:** os ids dos campos personalizados mudam de um Jira para outro. `ficha.campos` usa o `editmeta` do card, que traz também as opções e já diz o que aquele tipo de card tem.
- **Movimentos vêm do fluxo do Jira:** não há lista de destinos no código. Cada movimento traz os campos da tela que o Jira abriria, e a janela os pede antes.
- **Coluna sem alerta é lembrada com outra marca** (`monitor.FORA`): assim, um card que volta a uma coluna com alerta avisa de novo. Um card que quem usa acabou de mover pela janela não avisa por 10 minutos.
- **`todas` deixa de fora os concluídos:** o board é para o que falta fazer, e o que foi entregue está no relatório. Vale a categoria do status no Jira, e não o nome da coluna.
- **Resposta é o último comentário não ser de quem usa:** comparar `updated` avisaria também de edições e mudanças de coluna. O estado guarda o id do último comentário avisado em cada card. A busca do Jira corta os comentários de cards longos; nesse caso, o último é pedido à parte.
- **"Já vi" guarda o id do comentário, e não um sim ou não:** um comentário novo tem outro id, e por isso volta a contar e a avisar sem nenhuma limpeza. A janela manda o id que mostrava, e o daemon recusa se já houver outro. Fica só em `estado.json`, nunca no Jira.
- **Relatório pelo Jira, e não pelo histórico:** o histórico só sabe do que aconteceu com o daemon aberto. A data é `statusCategoryChangedDate`, porque `resolutiondate` fica vazia em muitos fluxos. A busca pega um dia a mais de cada lado e a data deste PC decide, já que o fuso do perfil no Jira pode ser outro.
- **Lista vazia confere o acesso:** com token inválido, o Jira pode tratar a consulta como anônima e responder vazio em vez de erro.
- **Redirecionamentos bloqueados e só `.atlassian.net`:** o `urllib` repassaria o token ao destino.
- **Símbolo por tema:** azul no claro e branco no escuro, dentro da janela e nos popups. O ícone do programa é sempre azul sobre branco. O da bandeja tem fundo transparente e segue a barra de tarefas, não o tema escolhido: branco na escura e azul na clara.
- **WebView2 sem o carregador da Microsoft:** o Tk não desenha uma interface como esta, e o carregador seria uma dependência. `janela.py` chama a mesma função que ele chama, na biblioteca que vem com o Windows. Os números em `_metodo` são as posições dos métodos na interface COM e não mudam. Um navegador com `--app` foi descartado porque não deixa escolher a cor exata da barra de título.
- **Barra de título pelo DWM:** a cor fica em `janela.BARRA`, igual ao fundo da página, e a linha que as separa é da página.
- **Uso do Claude por `/usage`:** é respondido pelo próprio Claude Code, sem gastar uso. O texto não é um formato estável: se mudar, as barras somem, e nada mais falha. Durante uma conversa, o uso vem nos eventos `rate_limit_event`.
- **Animação de abertura:** `ui/abertura.js` usa os traços do próprio `medalhao.svg`, recortados pela silhueta. A página já sai do servidor com o tema em uso, para não piscar na cor errada. Ela não roda quando a janela abre direto em uma conversa nem com as animações do Windows desligadas.
- **Notificação vencida fica gravada em `pendente` até a resposta:** só os botões a tiram. Assim ela volta se o daemon for encerrado ou trocado com o alerta na tela. Adiar é só pôr `pendente` no futuro.
- **O alerta é conferido, e não disparado:** a cada segundo, `Alertas.sincronizar` recebe tudo o que está vencido e acerta a tela. Por isso apagar ou editar pela janela já reflete no alerta aberto, e a volta da suspensão do Windows não precisa de tratamento próprio.
- **O erro da entrada na concessão traz o texto do serviço:** só ele sabe se foi a senha ou um bloqueio por excesso de tentativas. A senha é retirada do texto.
- **Falta de credencial não invalida o `.env`:** ela aparece como pendência na aba. Um erro de configuração faria o daemon usar os valores padrão e parar o monitoramento do Jira.
- **Pesquisa sem índice de texto:** o histórico é lido inteiro quando a palavra é rara. Com 550 mil eventos (cerca de 5 anos) isso leva 0,3 s. O índice do SQLite que acha pedaços de palavra não aceita termos com menos de 3 letras, como `P1`, e só ignora acentos em versões que o Python 3.11 pode não ter. Por isso a coluna `busca` guarda o texto já sem acentos.
- **Sessão identificada pelo início:** só há um daemon por pasta, então o horário basta, e não há tabela de sessões.
- **Gregas desenhadas por código:** o gancho é uma lista de pontos em `gerar_assets.py`, usada na faixa e no anel.
- **Popup aberto fora da tela:** o Tk só calcula a quebra de linha de janelas já exibidas. O popup nasce fora da tela, é medido e então posicionado.
- **Saída forçada do daemon:** em raras ocasiões o `mainloop` do Tk demorou a atender o pedido de encerrar. A causa não foi encontrada. Depois de 5 s o daemon sai à força e registra no log onde estava.
- **Central de notificações pelo PowerShell:** a API é WinRT, que a biblioteca padrão não alcança. O script é fixo e o conteúdo vai pela entrada padrão. O clique chega por um endereço (`ikhnaie:ID`) porque receber direto exigiria um servidor COM. Como qualquer página pode abrir esse endereço, ele só mostra o popup e nunca age no card.
- **Atalho criado pelo daemon:** o Windows não permite trocar o ícone de um `.bat`, só o de um atalho, e todo `.bat` abre um console. Por isso o atalho chama o `pythonw` com `abrir.pyw`, e não o `.bat`, que fica para a primeira vez, para quando o Python muda de lugar e para os subcomandos. O `Ikhnaie.lnk` guarda caminhos completos, por isso não é versionado e é refeito se o projeto ou o Python mudar de pasta. Cópias na área de trabalho e na barra de tarefas são corrigidas ao abrir, porque guardam o ícone e o destino de quando foram feitas. Se `app.ico` mudar de nome, é isso que as atualiza.
- **Início com o Windows pelo registro (`Run`):** é por usuário e dispensa administrador. O valor fica só no registro, sem cópia nas preferências, para o switch mostrar sempre a verdade, inclusive se a pessoa desativar pelo Gerenciador de Tarefas. Se a pasta mudar, o daemon refaz o caminho ao abrir. Os testes usam outra chave: nunca mexa na de quem roda.
- **Identidade da janela:** sem um `AppUserModelID` próprio, a barra de tarefas juntaria a janela aos outros programas em Python.
- **Conversa dentro do daemon:** é o que permite fechar a janela com o Claude trabalhando. Em troca, encerrar o daemon interrompe o Claude; a cópia de trabalho fica e a conversa pode continuar dela.
- **Mensagens numeradas:** a conversa é carregada por um caminho e atualizada por outro. A `versao` evita que uma atualização antiga cubra a carga.
- **Plano e execução são conversas separadas:** a execução roda em outra pasta, e o Claude Code guarda as conversas por pasta. O plano aprovado vai no pedido.

## Como estender

- **Novo comando:** adicione um `case` em `Daemon._executar_pedido` e um botão com `pedir("<comando>")` em `ui/app.js`.
- **Novo tipo de mensagem:** acrescente com `Conversa.acrescentar` e desenhe em `desenharItem`, em `ui/app.js`.
- **Nova configuração:** campo em `Config`, leitura em `carregar`, `.env.example` e README. Um teste garante que o exemplo e os padrões são iguais.
- **Nova fonte de cards:** crie um módulo que entregue objetos `Card` a `Daemon._avisar`. O popup funciona com qualquer `Card`; `acoes=True` liga os botões do Jira e o contador.

## Antes de concluir uma mudança

1. Rode `py -3 -m unittest`.
2. Abra pelo `Ikhnaie.bat`, use **Ajustes > Testar popup** e confira a janela e o popup nos dois temas.
3. Veja se o log da sessão não tem `ERROR` inesperado.
4. Atualize README e AGENTS.md se o comportamento mudou.
