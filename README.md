<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/ikhnaie-claro.svg">
  <img src="assets/ikhnaie.svg" alt="Logo do Ikhnaie" width="200">
</picture>

# I K H N A I E

**Fica de olho nos seus boards do Jira, avisa de cada card novo e deixa você pegar o card ali mesmo, no popup.**

![Windows](https://img.shields.io/badge/Windows-11-0078D6?style=for-the-badge&logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Jira](https://img.shields.io/badge/Jira-Cloud-BEA678?style=for-the-badge&logo=jira&logoColor=white)
![Sem dependências](https://img.shields.io/badge/Depend%C3%AAncias-nenhuma-2EA043?style=for-the-badge)

[Instalação](#-instalação) •
[Como usar](#-como-usar) •
[Popups](#-popups) •
[Resolver](#-resolver-com-o-claude) •
[Configuração](#%EF%B8%8F-configuração) •
[Arquivos](#-arquivos)

</div>

---

## ✨ O que é esta ferramenta e para quê foi criada?

O Ikhnaie é um programa de resolução de problemas que roda em segundo plano no Windows. Ele foi criado para uso pessoal, com o objetivo de não deixar nenhum card passar despercebido: em vez de abrir o Jira toda hora para ver se chegou algo, você é avisado e decide na hora o que fazer.

O Jira é a primeira fonte de problemas. Outras fontes e ações virão.

## ✨ O que ele faz

| | |
|---|---|
| 🔔 **Avisa na hora** | Um popup mostra o card novo com coluna, prioridade, responsável e descrição, sem roubar o foco da janela em uso |
| 🙋 **Pega o card no popup** | Um clique em **Atrelar a mim** coloca você como responsável no Jira |
| 🤖 **Resolve com o Claude** | O Claude lê o card e os seus repositórios, propõe um plano e, se você aprovar, faz a mudança em uma branch nova |
| ⏰ **Lembra de novo** | Se o card continuar sem você pegar, o aviso se repete a cada 30 minutos |
| 📋 **Boards no console** | Um menu lista os cards de cada board: os seus, os sem responsável e os de quem você escolher |
| 🏛️ **Discreto** | Fica na bandeja do Windows. O console pode ser fechado sem interromper nada |
| 📝 **Tudo registrado** | Cada sessão tem um log com os cards, as suas escolhas e os erros |

## 🚀 Instalação

> [!NOTE]
> Requer Windows 11, Python 3.11 ou mais novo e uma conta no Jira Cloud (endereços `.atlassian.net`). Não há pacotes para instalar.

1. Instale o Python, se ainda não tiver:
   ```powershell
   winget install Python.Python.3.13
   ```
2. Crie um token em [id.atlassian.com](https://id.atlassian.com/manage-profile/security/api-tokens): clique em **Create API token** (a opção sem escopos) e copie o token.
3. Dê dois cliques em **`Ikhnaie.bat`**. Na primeira vez, ele cria o arquivo `.env` e o atalho **`Ikhnaie`**, com o ícone da estátua. O atalho abre o programa como o `.bat` e pode ser copiado para a área de trabalho. Para deixá-lo na barra de tarefas, clique com o botão direito no ícone da janela aberta e escolha **Fixar na barra de tarefas**.
4. No menu, escolha **Opções > Abrir configuração** e preencha `JIRA_SITE`, `JIRA_EMAIL` e `JIRA_TOKEN`.
5. Salve. Em alguns segundos deve aparecer `Conectado ao Jira como` e o seu nome.

> [!TIP]
> O token fica só no `.env`, que **não vai para o git**, e nunca é gravado nos logs. Ele dá o mesmo acesso que você tem no Jira e tem validade: quando expirar, o Ikhnaie avisa com um popup e basta criar outro.

## 🎯 Como usar

Abra o **`Ikhnaie.bat`** e escolha o board. Aparecem os cards das colunas monitoradas que estão com você, sem responsável ou com alguém de `OUTROS_RESPONSAVEIS`. Ao abrir um card, você vê os detalhes e pode atrelá-lo a você, abri-lo no Jira ou resolvê-lo com o Claude.

| Tecla | O que faz |
|---|---|
| `1` a `9` | Abre a opção com esse número. **Atrelar a mim**, **Resolver** e **Encerrar** ainda pedem `Enter` |
| `↑` `↓` | Escolhe uma opção |
| `Enter` | Confirma a opção escolhida |
| `Esc` | Volta para a tela anterior |

### 🔔 Popups

Um card gera popup quando:

- **aparece em uma coluna monitorada:** foi criado nela, movido para ela ou mudou de responsável;
- **continua sem você pegar:** está sem responsável ou com alguém de `OUTROS_RESPONSAVEIS`, e já se passaram 30 minutos desde o último aviso.

| Botão | O que faz |
|---|---|
| **Atrelar a mim** | Coloca você como responsável no Jira. Se outra pessoa já tiver pegado o card, nada muda e o popup avisa |
| **Resolver sem atrelar a mim** | Abre a janela do Claude para o card, sem mudar o responsável. Veja [abaixo](#-resolver-com-o-claude) |
| **Resolver dando contexto ao Claude** | Igual ao anterior, mas antes você conta o que acha que é |
| **Não fazer nada** | Fecha o popup. É escolhido sozinho quando o contador de 40 segundos chega a zero, e o card vai para a central de notificações |
| **Abrir no Jira** | Abre o card no Chrome, mesmo que ele não seja o seu navegador padrão |
| **Copiar** | Copia as informações do card |

Se o tempo acabar sem você tocar no popup, o card fica guardado na **central de notificações** do Windows (`Win` + `N`). Clicar nele reabre o popup com os botões. Se você usar qualquer botão, ou fechar no ✕, ele não vai para lá.

> [!NOTE]
> Na primeira execução, os cards que já estavam nos boards não geram popup na hora, só o lembrete. Os que chegarem com o Ikhnaie desligado ou pausado aparecem quando ele voltar, se ainda estiverem lá. Comentários e edições não geram popup.

### 🤖 Resolver com o Claude

Usa o [Claude Code](https://claude.com/claude-code) instalado no seu PC, com a sua assinatura. Para ligar, entre na sua conta com `claude auth login` e preencha `RESOLVER_PASTA` no `.env` com a pasta onde estão os repositórios.

1. **Atualização:** busca as novidades de cada repositório e faz pull nos que estão limpos. Os que têm alterações suas ficam como estão.
2. **Plano:** o Claude lê o card, os comentários e o código, sem alterar nada, e mostra diagnóstico, passos, riscos e dúvidas.
3. **Sua decisão:** aprove, peça ajustes ou cancele.
4. **Branches:** para cada repositório que muda, você escolhe a branch de base e a branch nova do push.
5. **Execução:** o Claude altera uma cópia separada, criada ao lado do repositório (`<repositório>-<card>-ikhnaie`).
6. **Revisão:** veja as alterações e escolha entre push, push com merge em outra branch, continuar a conversa com o Claude, guardar ou descartar.

> [!IMPORTANT]
> Nada vai para o GitHub sem você confirmar. `main`, `master`, `stg`, `dev` e a branch padrão do repositório nunca recebem push direto: nesses casos, o Ikhnaie abre a página do PR.

> [!NOTE]
> O card e os trechos de código lidos são enviados ao Claude pela sua conta. Ele não roda comandos nessa etapa, então os testes ficam com você ou com a opção **Conversar com o Claude**, que pede permissão antes de cada comando. Arquivos `.env` e chaves não são lidos, e os anexos do card também não.

#### Dando contexto

Escolha **Resolver com o Claude dando contexto** no console, ou **Resolver dando contexto ao Claude** no popup, quando você já tem uma ideia do problema. Antes do plano, a janela pede que você conte o que sabe: escreva ou cole o texto e aperte `Enter` em uma linha vazia. O Claude começa a investigação por aí e diz, no diagnóstico, se o código confirma ou contradiz a sua hipótese.

### 🗂️ Bandeja

O Ikhnaie roda em segundo plano, com o símbolo na bandeja (na setinha de ícones ocultos):

| Opção | O que faz |
|---|---|
| **Abrir console** | Abre ou traz para a frente a janela do console (ou clique no ícone) |
| **Pausar monitoramento** | Interrompe as consultas ao Jira até você retomar |
| **Testar popup** | Mostra um popup de exemplo, que não altera nada no Jira |
| **Abrir configuração** | Abre o `.env` |
| **Abrir pasta de logs** | Abre a pasta `logs/` |
| **Encerrar** | Encerra o Ikhnaie |

> [!IMPORTANT]
> Fechar o console no X **não** encerra o programa. Para encerrar, use o **Encerrar** da bandeja, **Opções > Encerrar o Ikhnaie** no console ou:
> ```powershell
> .\Ikhnaie.bat encerrar
> ```

## 🧩 Como funciona

```
Ikhnaie.bat ─► console (menus) ◄──► daemon (fundo) ◄──► Jira
                                      │
                                      ├──► popups
                                      ├──► bandeja
                                      └──► logs
```

O daemon consulta os boards a cada 30 segundos e compara com a consulta anterior, por isso um card novo pode levar até esse tempo para aparecer. A única coisa que ele altera no Jira é o responsável do card, e só quando você escolhe **Atrelar a mim**.

## ⚙️ Configuração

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
| `BOARD_1_NOME` | Nome do board, igual ao do Jira (`Suporte`) |
| `BOARD_1_COLUNAS` | Colunas monitoradas, separadas por vírgula (`Primeira resposta, A Fazer`) |
| `BOARD_1_ALERTA` | `sim` mostra popup e lembretes; `não` deixa os cards só no console (`sim`) |
| `BOARD_2_NOME` | `Melhorias e estabilização` |
| `BOARD_2_COLUNAS` | `A Fazer` |
| `BOARD_2_ALERTA` | `não` |
| `OUTROS_RESPONSAVEIS` | Pessoas cujos cards também aparecem, separadas por vírgula |

Para mais boards, continue a numeração: `BOARD_3_NOME`, `BOARD_3_COLUNAS`... Sem a linha `ALERTA`, o board avisa.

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

## 📁 Arquivos

| Caminho | Conteúdo |
|---|---|
| `.env` | Acesso ao Jira e preferências (local, fora do git) |
| `.env.example` | Modelo do `.env`, com os valores padrão |
| `logs/[LOG] Sessão DD-MM-AAAA_HH-MM-SS.log` | Log de cada sessão |
| `data/` | Cards já avisados, para não repetir popups |
| `assets/` | Símbolo, ícones e cabeçalho |
| [`AGENTS.md`](AGENTS.md) | Arquitetura e regras para quem altera o código |

## 🛠️ Problemas comuns

| Sintoma | O que fazer |
|---|---|
| `e-mail ou token do Jira inválido ou expirado` | Confira o e-mail, crie outro token e salve o `.env` |
| `site do Jira não encontrado` | Confira o `JIRA_SITE` |
| Um board, coluna ou pessoa não foi encontrado | Use no `.env` o mesmo nome que aparece no Jira |
| `você não está logado no Claude Code` | Rode `claude auth login` em um terminal |
| O Ikhnaie não inicia | Veja o arquivo mais recente em `logs/` |

## 📌 Observações

- O símbolo do cabeçalho aparece em alta resolução no **Windows Terminal 1.22 ou mais novo**. Em versões anteriores, aparece só o nome.
- O Windows 11 costuma esconder ícones novos. Para deixar o símbolo sempre visível, clique na seta `^` da barra de tarefas e arraste-o para fora.
- Para usar a central de notificações, o Ikhnaie registra o próprio nome e o endereço `ikhnaie:` no Registro do Windows, só para o seu usuário (`HKCU\Software\Classes`). Se mudar o projeto de pasta, abra o `Ikhnaie.bat` uma vez para atualizar.
- Os logs antigos não são apagados automaticamente.
- Para rodar os testes: `py -3 -m unittest`.

<div align="center">
<br>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/ikhnaie-claro.svg">
  <img src="assets/ikhnaie.svg" alt="" width="36">
</picture>
<br>
<sub>Feito para nenhum card passar despercebido.</sub>
</div>
