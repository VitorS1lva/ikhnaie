# Ikhnaie

![Ikhnaie](assets/cabecalho.png)

O Ikhnaie é um programa de resolução de problemas que fica rodando em segundo plano no Windows. Nesta primeira versão, ele monitora o Jira e mostra um popup com as informações de cada card novo.

## Requisitos

- Windows 11
- Python 3.11 ou mais novo, com o comando `py`
- Windows Terminal 1.22 ou mais novo, para exibir o símbolo no console

Não há pacotes para instalar: o Ikhnaie usa só o que já vem com o Python.

## Como usar

Dê dois cliques em **`Ikhnaie.bat`**. Ele inicia o Ikhnaie, coloca o símbolo na bandeja e abre o console. Se o Ikhnaie já estiver rodando, o `.bat` apenas traz o console para a frente.

Fechar o console **não** encerra o Ikhnaie: ele continua na bandeja. Para encerrar, use o comando `encerrar`, o menu da bandeja ou `Ikhnaie.bat encerrar`.

O Windows 11 costuma esconder ícones novos. Se o símbolo não aparecer, clique na seta `^` da barra de tarefas e arraste-o para fora.

## Conectar ao Jira

Funciona com o Jira Cloud (endereços `.atlassian.net`). O acesso é o da sua própria conta: não é preciso instalar nada no Jira.

1. Abra <https://id.atlassian.com/manage-profile/security/api-tokens>, clique em **Create API token** (a opção sem escopos) e copie o token.
2. No console do Ikhnaie, digite `config` e preencha `site`, `email` e `token`.
3. Salve e digite `recarregar`. O console deve mostrar `Conectado ao Jira como` e o seu nome.

O token dá o mesmo acesso que você tem no Jira. O Ikhnaie só lê, guarda o token apenas no `config.toml`, que está no `.gitignore`, e nunca o grava nos logs. O token tem validade: quando expirar, o Ikhnaie avisa com um popup e basta criar outro.

### Escolher o que monitorar

O filtro `jql` usa a busca avançada do Jira. O padrão são os cards atribuídos a você e não concluídos. Outros exemplos:

```toml
# Cards de um projeto ainda sem responsável
jql = 'project = ABC AND assignee IS EMPTY AND statusCategory != Done'

# Cards de prioridade alta de um projeto
jql = 'project = ABC AND priority = "P2 - Alta" AND statusCategory != Done'
```

Teste o filtro na busca do Jira antes de usar.

### O que vira popup

- Todo card que passa a aparecer no filtro: porque foi criado, foi atribuído a você ou mudou de status, por exemplo. Se sair do filtro e voltar, avisa de novo.
- Na primeira consulta de cada filtro, só o que chegar dali em diante. Depois disso, o que chegar com o Ikhnaie desligado ou pausado aparece quando ele voltar, se ainda estiver no filtro.
- **Não** geram popup: comentários e edições em cards que já estavam no filtro.

## Comandos do console

| Comando | O que faz |
| --- | --- |
| `ajuda` | Lista os comandos |
| `status` | Situação do monitoramento e da sessão |
| `testar` | Mostra um popup de exemplo |
| `cards` | Lista os últimos 20 cards da sessão |
| `abrir N` | Mostra de novo o popup do card N |
| `pausar` / `retomar` | Interrompe e retoma as consultas ao Jira |
| `config` | Abre o `config.toml` |
| `recarregar` | Aplica as mudanças do `config.toml` |
| `logs` | Abre a pasta de logs |
| `nivel NIVEL` | Muda o nível dos eventos mostrados no console |
| `limpar` | Limpa a tela e redesenha o cabeçalho |
| `sair` | Fecha só o console |
| `encerrar` | Encerra o Ikhnaie |

## Configuração

O `config.toml` é criado na primeira execução, a partir do `config.example.toml`.

| Chave | Padrão | Significado |
| --- | --- | --- |
| `jira.site` | vazio | Endereço do Jira (`suaempresa.atlassian.net`) |
| `jira.email` | vazio | E-mail da sua conta Atlassian |
| `jira.token` | vazio | Token de API |
| `jira.jql` | atribuídos a você e não concluídos | Filtro dos cards monitorados |
| `jira.intervalo_segundos` | `30` | Intervalo entre consultas (15 a 3600) |
| `popup.fechar_apos_segundos` | `0` | `0` mantém o popup até você fechar |
| `popup.maximo_visiveis` | `3` | Popups simultâneos; os demais esperam na fila |
| `popup.som` | `true` | Toca o som de notificação do Windows |
| `log.nivel` | `"TRACE"` | Nível mínimo gravado no arquivo |

## Logs

Cada execução gera um arquivo em `logs/`:

```
[LOG] Sessão 15-12-2026_12-05-36.log
```

Cada linha traz data, nível, área e mensagem:

```
15/12/2026 12:06:35.857 | TRACE    | jira     | Consulta: 6 no filtro, 1 novo(s)
15/12/2026 12:06:35.873 | INFO     | daemon   | Novo card: ABC-123  API fora do ar
```

Os níveis são `TRACE`, `DEBUG`, `INFO`, `WARNING`, `ERROR` e `CRITICAL`. Em `TRACE`, o conteúdo completo dos cards novos vai para o arquivo. Se os cards tiverem dados sensíveis, use `nivel = "DEBUG"`. Os logs antigos não são apagados automaticamente.

## Problemas comuns

| Sintoma | O que fazer |
| --- | --- |
| `e-mail ou token do Jira inválido ou expirado` | Confira o e-mail, crie outro token e digite `recarregar` |
| `o Jira recusou o filtro` | Corrija o `jql`; a mensagem traz o motivo dado pelo Jira |
| `site do Jira não encontrado` | Confira o endereço em `jira.site` |
| O console mostra o nome em texto, sem o símbolo | Atualize o Windows Terminal pela Microsoft Store |
| O Ikhnaie não inicia | Veja o arquivo mais recente em `logs/` |

## Desenvolvimento

A arquitetura e as regras do código estão em [AGENTS.md](AGENTS.md).

```powershell
py -3 -m unittest
```
