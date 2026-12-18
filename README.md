<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/medalhao-claro.svg">
  <img src="assets/medalhao.svg" alt="Medalhão do Ikhnaie: uma estátua grega dentro de um anel de gregas" width="260">
</picture>

# Ι Κ Η Ν Α Ι Ε

**Ikhnaie: fica de olho nos seus boards do Jira, avisa de cada card novo e ajuda você a resolvê-lo.**

![Versão 2.5.4](https://img.shields.io/badge/vers%C3%A3o-2.5.4-011586?style=flat-square&labelColor=white)
![Windows 11](https://img.shields.io/badge/Windows-11-011586?style=flat-square&labelColor=white)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-011586?style=flat-square&labelColor=white)
![Jira Cloud](https://img.shields.io/badge/Jira-Cloud-011586?style=flat-square&labelColor=white)
![Sem dependências](https://img.shields.io/badge/depend%C3%AAncias-nenhuma-011586?style=flat-square&labelColor=white)

[Α Instalação](#instalacao) · [Β Como usar](#usar) · [Γ Popups](#popups) · [Δ Resolver](#resolver) · [Ε Como funciona](#funciona) · [Ζ Configuração](#configuracao) · [Η Arquivos](#arquivos) · [Θ Problemas comuns](#problemas)

</div>

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

## O que é e para que foi criado

O Ikhnaie é um programa de resolução de problemas que roda em segundo plano no Windows. Ele foi criado para uso pessoal, com o objetivo de não deixar nenhum card passar despercebido: em vez de abrir o Jira toda hora para ver se chegou algo, você é avisado e decide na hora o que fazer.

O Jira é a primeira fonte de problemas. Outras fontes e ações virão.

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/telas/board-escuro.png">
  <img src="assets/telas/board-claro.png" alt="Board de exemplo, com os cards por coluna e as cores de dono e prioridade" width="860">
</picture>

</div>

| | |
|---|---|
| **Avisa na hora** | Um popup mostra o card novo com coluna, prioridade, responsável e descrição, sem roubar o foco da janela em uso |
| **Pega o card no popup** | Um clique em **Atrelar a mim** coloca você como responsável no Jira |
| **Resolve com o Claude** | Uma conversa em que o Claude lê o card e os seus repositórios, propõe um plano e, se você aprovar, faz a mudança em uma branch nova |
| **Lembra de novo** | Se o card continuar sem você pegar, o aviso se repete a cada 30 minutos |
| **Mostra de quem é** | Cores para o dono, a prioridade e o board de cada card |
| **Tema claro e escuro** | Branco e azul ou preto e branco, na janela e nos popups |
| **Discreto** | Fica na bandeja do Windows. A janela pode ser fechada sem interromper nada |
| **Mostra o que você entregou** | Um relatório com os cards concluídos em qualquer período |
| **Lembra do que você marcar** | Notificações suas, no meio da tela: uma vez, em dias da semana ou todo mês |
| **Tudo registrado** | Um histórico pesquisável com os cards, as suas escolhas, as conversas e os erros de todas as sessões |

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

<a id="instalacao"></a>

## Α · Instalação

> [!NOTE]
> Requer Windows 11, Python 3.11 ou mais novo e uma conta no Jira Cloud (endereços `.atlassian.net`). Não há pacotes para instalar. A janela usa o WebView2, que já vem no Windows 11.

1. Instale o Python, se ainda não tiver:
   ```powershell
   winget install Python.Python.3.13
   ```
2. Crie um token em [id.atlassian.com](https://id.atlassian.com/manage-profile/security/api-tokens): clique em **Create API token** (a opção sem escopos) e copie o token.
3. Dê dois cliques em **`Ikhnaie.bat`**. Na primeira vez, ele cria o arquivo `.env` e o atalho **`Ikhnaie`**, com o ícone da estátua. O atalho abre o programa sem a janela preta do `.bat` e pode ser copiado para a área de trabalho. Para deixá-lo na barra de tarefas, clique com o botão direito no ícone da janela aberta e escolha **Fixar na barra de tarefas**.
4. Na janela, clique em **Abrir configuração** e preencha `JIRA_SITE`, `JIRA_EMAIL` e `JIRA_TOKEN`.
5. Salve. Em alguns segundos os seus boards aparecem na janela.

> [!TIP]
> O token fica só no `.env`, que **não vai para o git**, e nunca é gravado nos logs. Ele dá o mesmo acesso que você tem no Jira e tem validade: quando expirar, o Ikhnaie avisa com um popup e basta criar outro.

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

<a id="usar"></a>

## Β · Como usar

Abra pelo atalho **`Ikhnaie`**. O **`Ikhnaie.bat`** faz o mesmo, mas mostra a janela preta por um instante. Ao abrir, a logo se desenha na tela e vai para o menu; um clique ou `Esc` pula a animação. À esquerda ficam o histórico, o relatório, as notificações, os boards e as conversas com o Claude. Cada board mostra, por coluna, os cards que estão com você, sem responsável ou com alguém de `OUTROS_RESPONSAVEIS`. Clique em um card para [abri-lo por inteiro](#card), ou arraste-o para mudar de coluna. Com a janela estreita, no canto da tela, as colunas ficam uma sobre a outra.

As cores dizem em que pé está cada card:

| | Verde | Vermelho | Amarelo | Azul |
|---|---|---|---|---|
| **Dono** | Você | Ninguém | Alguém de `OUTROS_RESPONSAVEIS` | |
| **Prioridade** | | P1 e P2 | P3 e P4 | Qualquer outra |
| **Board** | `BOARD_3` | `BOARD_2` | `BOARD_1` | `BOARD_4` |

As cores dos boards podem ser trocadas no `.env`.

<a id="card"></a>

### O card

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/telas/card-escuro.png">
  <img src="assets/telas/card-claro.png" alt="Card de exemplo aberto, com textos, comentários e campos" width="860">
</picture>

</div>

O card abre como no Jira, e o que você muda nele é gravado lá na hora:

- **Campos:** responsável, prioridade, data de entrega e os de `CAMPOS_DO_CARD` (tamanho, desenvolvedor, revisor, primeira resposta, problema, causa raiz e solução). Clique no valor para alterar. Um campo que o tipo do card não tem não aparece.
- **Comentários:** leia todos e escreva o seu. Todos que têm acesso ao card no Jira veem o que você publica.
- **Mover:** escolha o destino no botão com o status, ou arraste o card para outra coluna ou para o nome de um board no menu. Só aparecem os destinos que o fluxo do Jira permite. Se o Jira pedir campos no movimento, como o motivo do bloqueio, o Ikhnaie pede também.

Se alguém tiver mudado o mesmo campo no Jira enquanto o card estava aberto, o Ikhnaie não grava por cima e mostra o valor novo. Textos com formatação, como listas e negrito, ficam só com o texto ao serem salvos por aqui.

### Quando alguém responde

Nas colunas de `BOARD_n_RESPOSTAS`, o que importa é quem comentou por último no card. Enquanto o último comentário é seu, ele aparece como **Aguardando resposta**. Quando outra pessoa comenta:

- o card sobe para o topo da coluna, em destaque, com o nome e o texto de quem respondeu;
- o número de respostas aparece ao lado do board, no menu;
- um popup avisa uma vez por comentário, mesmo com `ALERTA=não`.

O destaque sai quando você comenta no card ou clica no **✓** no canto dele, que quer dizer "já vi este retorno". O card deixa de contar no menu, e o próximo comentário de outra pessoa volta a contar e a avisar. Clicar de novo no ✓ desfaz. Nada muda no Jira.

Nessas colunas não há aviso de card novo nem lembrete.

Em **Ajustes** você troca o tema (claro, escuro ou igual ao Windows), escolhe se o Ikhnaie inicia com o Windows, pausa o monitoramento, testa o popup, abre a configuração e limpa o histórico. O botão ao lado de **Ajustes** alterna entre claro e escuro.

Com **Iniciar com o Windows** ligado, o Ikhnaie começa a monitorar quando você entra no Windows, direto na bandeja e sem abrir a janela. Vale só para o seu usuário e não pede administrador. Ele também aparece na aba de inicialização do Gerenciador de Tarefas. Desligue a opção antes de apagar a pasta do projeto.

### Histórico

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/telas/historico-escuro.png">
  <img src="assets/telas/historico-claro.png" alt="Histórico de exemplo, com os eventos da sessão atual e o campo de pesquisa" width="860">
</picture>

</div>

Mostra o que aconteceu na sessão atual: cards que chegaram, o que você escolheu nos popups, planos, envios, mensagens das conversas e erros. **Ver sessões anteriores** continua a lista para trás.

A pesquisa procura em todas as sessões por card, sistema (o nome do repositório) ou qualquer palavra, com ou sem acento. Com mais de uma palavra, mostra só o que tem todas. Clicar em um card abre a conversa dele, os detalhes ou o Jira, nessa ordem, conforme o que ainda existir.

Nada é apagado sozinho. Em **Ajustes > Histórico** você vê o tamanho e apaga o que for anterior a uma data. Apagar uma conversa também tira as mensagens dela do histórico.

### Relatório

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/telas/relatorio-escuro.png">
  <img src="assets/telas/relatorio-claro.png" alt="Relatório de exemplo, com os cards entregues por mês e o filtro de datas" width="860">
</picture>

</div>

Mostra os cards que você entregou, separados por mês e com o total de cada tipo. Escolha um período pronto (este mês, mês passado, este ano ou tudo) ou as datas em **De** e **Até**, que também entram na conta. Com **De** vazio, vale desde o primeiro card. Clique em um card para abri-lo.

Conta como entregue o card que está concluído no Jira e tem você como responsável ou no campo **Desenvolvedor**. A data é a da conclusão. Um card reaberto sai do relatório até ser concluído de novo. Os dados vêm do Jira a cada consulta, de todos os projetos que você acessa, e não só dos boards monitorados.

### Notificações

Crie avisos seus, que aparecem no meio da tela na hora marcada. Dê um título, uma mensagem se quiser, e escolha quando:

- **Uma vez:** em uma data.
- **Dias da semana:** nos dias que você marcar, toda semana.
- **Todo mês:** em um dia do mês. Se o mês não tiver esse dia, vale o último.

Cada notificação pode ter até 24 horários no dia. O alerta fica na tela, sem roubar o foco, até você escolher:

| Botão | O que faz |
|---|---|
| **Já fiz** | Encerra o aviso. Se ele se repete, volta no próximo horário |
| **Me notifique em 30 minutos** | Fecha o alerta e mostra de novo daqui a 30 minutos |

Na lista você liga, desliga, edita e apaga cada uma. O Ikhnaie precisa estar aberto, ao menos na bandeja: um horário que passou com ele fechado ou com o PC desligado aparece uma vez quando ele voltar. Pausar o monitoramento do Jira não pausa as notificações.

### Concessão

Aba opcional, que só aparece quando configurada no `.env`. Ela entra em um site com a sua conta e envia o pedido de acesso de um certificado a um ou mais sistemas, com prazo. A resposta do site aparece na tela.

O código não conhece esse serviço: endereço, caminhos, nomes dos campos e credenciais ficam só no `.env`. O formato está explicado no `.env.example`, na parte **Concessão**. A senha fica no arquivo sem criptografia, como o token do Jira.

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

<a id="popups"></a>

## Γ · Popups

Um card gera popup quando:

- **aparece em uma coluna monitorada:** foi criado nela, movido para ela ou mudou de responsável;
- **continua sem você pegar:** está sem responsável ou com alguém de `OUTROS_RESPONSAVEIS`, e já se passaram 30 minutos desde o último aviso.

| Botão | O que faz |
|---|---|
| **Atrelar a mim** | Coloca você como responsável no Jira. Se outra pessoa já tiver pegado o card, nada muda e o popup avisa |
| **Resolver sem atrelar a mim** | Abre a conversa com o Claude para o card, sem mudar o responsável. Veja [abaixo](#resolver) |
| **Resolver dando contexto ao Claude** | Igual ao anterior, mas antes você conta o que acha que é |
| **Não fazer nada** | Fecha o popup. É escolhido sozinho quando o contador de 40 segundos chega a zero, e o card vai para a central de notificações |
| **Abrir no Jira** | Abre o card no Chrome, mesmo que ele não seja o seu navegador padrão |
| **Copiar** | Copia as informações do card |

Se o tempo acabar sem você tocar no popup, o card fica guardado na **central de notificações** do Windows (`Win` + `N`). Clicar nele reabre o popup com os botões. Se você usar qualquer botão, ou fechar no ✕, ele não vai para lá.

> [!NOTE]
> Na primeira execução, os cards que já estavam nos boards não geram popup na hora, só o lembrete. Os que chegarem com o Ikhnaie desligado ou pausado aparecem quando ele voltar, se ainda estiverem lá. Comentários e edições não geram popup.

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

<a id="resolver"></a>

## Δ · Resolver com o Claude

Usa o [Claude Code](https://claude.com/claude-code) instalado no seu PC, com a sua assinatura. Para ligar, entre na sua conta com `claude auth login` e preencha `RESOLVER_PASTA` no `.env` com a pasta onde estão os repositórios.

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/telas/conversa-escuro.png">
  <img src="assets/telas/conversa-claro.png" alt="Conversa de exemplo, com a explicação do Claude, as alterações no código e as opções de envio" width="860">
</picture>

</div>

Cada card tem a sua conversa, e todo o processo acontece nela:

1. **Atualização:** busca as novidades de cada repositório e faz pull nos que estão limpos. Os que têm alterações suas ficam como estão.
2. **Plano:** o Claude lê o card, os comentários e o código, sem alterar nada, e mostra diagnóstico, passos, riscos e dúvidas.
3. **Sua decisão:** aprove, encerre ou escreva o que mudar.
4. **Branches:** para cada repositório que muda, você escolhe a branch de base e a branch nova do push.
5. **Execução:** o Claude altera uma cópia separada, criada ao lado do repositório (`<repositório>-<card>-ikhnaie`).
6. **Revisão:** veja as alterações, peça mudanças e escolha entre enviar para o GitHub (com merge opcional em outra branch), testar no terminal, guardar ou descartar.

`Enter` envia a mensagem e `Shift` + `Enter` quebra a linha. O botão de parar interrompe o Claude, e a conversa continua de onde estava. Você pode fechar a janela enquanto ele trabalha: o botão na barra de tarefas pisca quando ele espera você, e a conversa fica na lista.

> [!WARNING]
> Encerrar o Ikhnaie interrompe o Claude. O que já foi alterado continua na cópia, e **Continuar este card** retoma dela.

> [!IMPORTANT]
> Nada vai para o GitHub sem você confirmar. `main`, `master`, `stg`, `dev` e a branch padrão do repositório nunca recebem push direto: nesses casos, o Ikhnaie abre a página do PR.

> [!NOTE]
> O card e os trechos de código lidos são enviados ao Claude pela sua conta. Ele não roda comandos nessa etapa, então os testes ficam com você ou com a opção **Testar no terminal**, que pede permissão antes de cada comando. Arquivos `.env` e chaves não são lidos, e os anexos do card também não.

### Imagens, pastas e uso

| | |
|---|---|
| **Imagem** | Cole com `Ctrl` + `V`, arraste para a conversa ou use o botão. Até 5 por mensagem |
| **Pasta** | Dá ao Claude acesso a uma pasta do seu PC, além dos repositórios. Ele pode ler, mas não alterar. Vale para a conversa toda, até você tirar |
| **Contexto da conversa** | O círculo ao lado do botão de enviar mostra quanto da memória do Claude a conversa ocupa |
| **Uso da assinatura** | As barras no menu lateral mostram o uso da sessão de 5 horas e o da semana. Passe o mouse para ver quando renovam e clique para atualizar. A consulta não gasta uso |

### Dando contexto

Escolha **Resolver dando contexto**, na janela ou no popup, quando você já tem uma ideia do problema. Antes do plano, a conversa pergunta o que você sabe. O Claude começa a investigação por aí e diz, no diagnóstico, se o código confirma ou contradiz a sua hipótese.

### Bandeja

O Ikhnaie roda em segundo plano, com o símbolo na bandeja (na setinha de ícones ocultos):

| Opção | O que faz |
|---|---|
| **Abrir o Ikhnaie** | Abre ou traz para a frente a janela (ou clique no ícone) |
| **Pausar monitoramento** | Interrompe as consultas ao Jira até você retomar |
| **Testar popup** | Mostra um popup de exemplo, que não altera nada no Jira |
| **Abrir configuração** | Abre o `.env` |
| **Abrir pasta de logs** | Abre a pasta `logs/` |
| **Encerrar** | Encerra o Ikhnaie |

> [!IMPORTANT]
> Fechar a janela no X **não** encerra o programa. Para encerrar, use o **Encerrar** da bandeja, **Ajustes > Encerrar o Ikhnaie** ou:
> ```powershell
> .\Ikhnaie.bat encerrar
> ```

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

<a id="funciona"></a>

## Ε · Como funciona

```
Ikhnaie.bat ─► daemon (fundo) ◄──► Jira
                  │
                  ├──► janela (boards, conversas e ajustes)
                  ├──► popups e bandeja
                  ├──► Claude Code
                  └──► logs
```

O daemon consulta os boards a cada 30 segundos e compara com a consulta anterior, por isso um card novo pode levar até esse tempo para aparecer. Para não esperar, use o botão de atualizar ao lado de **Boards**, no menu. Ele só altera o Jira quando você atrela, edita, comenta ou move um card. O Claude nunca altera o Jira.

A janela é atendida pelo próprio Ikhnaie, em um endereço que só existe no seu PC e só abre com um código de uso único. Ela não carrega nada da internet.

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

<a id="configuracao"></a>

## Ζ · Configuração

Tudo fica no `.env`, criado a partir do [`.env.example`](.env.example). As mudanças são aplicadas sozinhas ao salvar. Se houver um erro no arquivo, um popup avisa e a configuração anterior continua valendo.

<details>
<summary><b>Acesso ao Jira</b></summary>

| Chave | Descrição |
|---|---|
| `JIRA_SITE` | Endereço do Jira, como `suaempresa.atlassian.net` |
| `JIRA_EMAIL` | E-mail da conta dona do token |
| `JIRA_TOKEN` | Token de API |

</details>

<details>
<summary><b>Boards</b></summary>

| Chave | Descrição |
|---|---|
| `BOARD_1_NOME` | Nome do board, igual ao do Jira (`Bloqueios`) |
| `BOARD_1_COLUNAS` | Colunas monitoradas, separadas por vírgula, ou `todas` (`Aguardando cliente, Bloqueado`) |
| `BOARD_1_RESPOSTAS` | Das colunas acima, aquelas em que você espera alguém responder (`Aguardando cliente`) |
| `BOARD_1_ALERTA` | `sim` mostra popup e lembretes; `não` deixa os cards só na janela; com nomes de colunas, só elas alertam (`não`) |
| `BOARD_1_COR` | Cor do board: `vermelho`, `verde`, `amarelo` ou `azul` (`amarelo`) |
| `BOARD_2_...` | `Suporte`, com `todas` as colunas, alerta em `Primeira resposta, A Fazer` e cor `vermelho` |
| `BOARD_3_...` | `Melhorias e estabilização`, com `todas` as colunas, sem alerta e cor `verde` |
| `BOARD_4_...` | `Revisão, teste e deploy`, com `todas` as colunas, sem alerta e cor `azul` |
| `OUTROS_RESPONSAVEIS` | Pessoas cujos cards também aparecem, separadas por vírgula |
| `CAMPOS_DO_CARD` | Campos do card aberto, além dos que todo card tem (`Tamanho, Desenvolvedor, Revisor, Primeira resposta, Problema, Causa raiz, Solução`) |

Para mais boards, continue a numeração: `BOARD_5_NOME`, `BOARD_5_COLUNAS`... Com `todas`, as colunas de concluídos não aparecem; para ver uma delas, escreva os nomes das colunas. Os boards e as colunas aparecem na janela na ordem do `.env`. Sem a linha `ALERTA`, o board avisa. Sem a linha `COR`, a cor segue a ordem dos boards.

</details>

<details>
<summary><b>Avisos</b></summary>

| Chave | Descrição |
|---|---|
| `INTERVALO_SEGUNDOS` | Intervalo entre as consultas ao Jira (30; de 15 a 3600) |
| `LEMBRETE_MINUTOS` | Intervalo dos lembretes (30; `0` desliga) |
| `POPUP_SEGUNDOS` | Tempo até **Não fazer nada** ser escolhido (40) |
| `POPUP_MAXIMO` | Popups ao mesmo tempo (3); os demais esperam na fila |
| `POPUP_SOM` | Toca o som de notificação do Windows (`sim` ou `não`) |

</details>

<details>
<summary><b>Resolver com o Claude</b></summary>

| Chave | Descrição |
|---|---|
| `RESOLVER_PASTA` | Pasta onde estão os repositórios, como `C:\Projetos`. Vazio desliga o botão |

</details>

<details>
<summary><b>Links</b></summary>

| Chave | Descrição |
|---|---|
| `NAVEGADOR` | `chrome` (padrão) ou `padrão`, para usar o navegador padrão do Windows. Sem o Chrome instalado, também usa o do Windows |

</details>

<details>
<summary><b>Logs</b></summary>

| Chave | Descrição |
|---|---|
| `LOG_NIVEL` | Nível mínimo gravado: `TRACE` (padrão), `DEBUG`, `INFO`, `WARNING`, `ERROR` ou `CRITICAL` |

Em `TRACE`, o conteúdo completo dos cards novos vai para o arquivo. Se os cards tiverem dados sensíveis, use `DEBUG`.

</details>

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

<a id="arquivos"></a>

## Η · Arquivos

| Caminho | Conteúdo |
|---|---|
| `.env` | Acesso ao Jira e preferências (local, fora do git) |
| `.env.example` | Modelo do `.env`, com os valores padrão |
| `logs/[LOG] Sessão DD-MM-AAAA_HH-MM-SS.log` | Log de cada sessão |
| `data/` | Banco do histórico (`historico.db`), conversas, cards já avisados, notificações, tema escolhido e perfil da janela |
| `assets/` | Símbolo, gregas, ícones e telas |
| [`AGENTS.md`](AGENTS.md) | Arquitetura e regras para quem altera o código |

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

<a id="problemas"></a>

## Θ · Problemas comuns

| Sintoma | O que fazer |
|---|---|
| `e-mail ou token do Jira inválido ou expirado` | Confira o e-mail, crie outro token e salve o `.env` |
| `site do Jira não encontrado` | Confira o `JIRA_SITE` |
| Um board, coluna ou pessoa não foi encontrado | Use no `.env` o mesmo nome que aparece no Jira |
| `você não está logado no Claude Code` | Rode `claude auth login` em um terminal |
| A interface abre no navegador, e não na janela | Instale o [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/) |
| O Ikhnaie não inicia | Veja o arquivo mais recente em `logs/` |

### Observações

- As conversas e o histórico têm conteúdo dos cards e do código, e as conversas, também as imagens que você mandar. Tudo fica só em `data/`, no seu PC, sem criptografia.
- Se um atalho na área de trabalho ou na barra de tarefas ainda mostrar o ícone antigo, abra o Ikhnaie: ele corrige as cópias sozinho. Se o Windows demorar a mostrar o novo, tecle `F5` na área de trabalho.
- O Windows 11 costuma esconder ícones novos. Para deixar o símbolo sempre visível, clique na seta `^` da barra de tarefas e arraste-o para fora.
- Para usar a central de notificações, o Ikhnaie registra o próprio nome e o endereço `ikhnaie:` no Registro do Windows, só para o seu usuário (`HKCU\Software\Classes`). Se mudar o projeto de pasta ou trocar o Python, abra o `Ikhnaie.bat` uma vez para atualizar isso e os atalhos.
- Os logs antigos não são apagados automaticamente.
- Para rodar os testes: `py -3 -m unittest`.

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/faixa-claro.svg">
  <img src="assets/faixa.svg" alt="" width="100%">
</picture>

</div>

<div align="center">
<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/ikhnaie-claro.svg">
  <img src="assets/ikhnaie.svg" alt="" width="44">
</picture>

<sub>Feito para nenhum card passar despercebido.</sub>

</div>
