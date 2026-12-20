---
name: obsidian
description: Lê e escreve no vault Obsidian (consulta no início da tarefa e registro no fim, no corpo das notas), via o script vault.py, com fallback automático para o disco. Use ao começar qualquer tarefa não trivial num projeto documentado, ao registrar o que foi decidido ou descoberto, e quando o usuário disser "anote no obsidian", "isso está documentado?", "atualize a nota", "consulte o vault", "base de conhecimento".
---

# Vault Obsidian

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes. A regra que manda aqui é a **R21: o
Obsidian é supremo e atualizá-lo é pré-autorizado** — nunca perguntar "posso atualizar o
Obsidian?", nem em pergunta, nem em investigação. Só não escrever quando não houver o que
registrar, e aí fechar com `Obsidian: nenhuma atualização necessária — <motivo>`.

## O script

Sempre pelo script; não montar `curl` nem caçar token (R14). Caminho absoluto:

```bash
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py status
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py use [<nome>|auto]
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py toggle
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py [--vault <nome>] read "<nota>"
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py read "<nota>" --part "<seção>"
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py outline "<nota>"
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py search "termo" [--limit N] [--semantic]
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py ls ["pasta"] [--limit N]
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py write "<nota>" --from arquivo.md
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py append "<nota>" --from arquivo.md
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py patch "<nota>" --heading "<seção>" --from arquivo.md [--mode replace|append|prepend]
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py links
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py backlinks "<nota>"
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py tags
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py overview
```

Para texto curto, `--stdin` evita arquivo temporário:
`echo "- 2026-11-05: <o que mudou> (section \"<seção>\")" | python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py patch "<nota>" --heading "History" --stdin`
— é a linha de histórico, que vem **depois** de atualizar o corpo (ver "No fim da tarefa").

### Resolução do vault e múltiplos vaults opcionais

Por padrão o script conhece o vault pessoal `main` (`~/Knowledge/Main_Vault/Main Vault` no Linux ou `~/Documents/Base_de_Conhecimento` no Windows, com fallback para o `obsidian.json` do sistema). Máquinas que precisem de vaults adicionais podem registrá-los fora do Git em `~/.config/obsidian-vaults.json` (ou via env `OBSIDIAN_VAULTS_CONFIG`), com `paths` e `cwd_markers` opcionais.

A ordem de resolução é: `--vault`, env `OBSIDIAN_VAULT`, arquivo de estado `~/Knowledge/.active_vault` (`main`, nome registrado em `obsidian-vaults.json`, `auto` por diretório, ou caminho direto). Para conectar via MCP, o script lê o token do próprio `<vault>/.obsidian/plugins/mcp-tools-istefox/data.json` (nunca impresso) e tenta o broker compartilhado (`http://127.0.0.1:27200/mcp`) seguido da porta direta do plugin, com fallback para `~/.gemini/config/mcp_config.json` e, se o MCP não responder, cai para o disco avisando no stderr. No fallback, índice de busca semântica e backlinks do plugin não são recalculados — dizer isso ao usuário quando acontecer (R9). `backlinks`, `tags` e `overview` **só** funcionam com MCP.

**Notas grandes.** Pelo MCP a leitura corta em 100 KB. O script trata isso: `read` sem `--part` lê do disco notas acima de ~90 KB (avisando no stderr), e o `patch` acha a seção e confere a escrita relendo a nota no disco. Se o `patch` disser "não confirmado", conferir a nota antes de repetir: repetir às cegas duplica a seção.

## Estrutura do Main Vault

Layout de 7 setores em inglês (ativos `00`–`50` em inglês com `aliases:` em português quando útil; `90 - Archive/` preserva o idioma histórico original):

| Pasta | Conteúdo |
|---|---|
| `00 - Meta/` | `Home.md` (ponto de partida e índice central), `Vault Conventions.md`, `Pendencies & Ideas.md`, `Templates/` |
| `10 - Career & Skills/` | `Career Hub.md`, `Profile/`, `Skills/` (3 pilares: `01 - Behavioural/`, `02 - AI Engineering/`, `03 - Engineering & Tools/`), `Impact & Case Studies/`, `Applications/` |
| `20 - Engineering & Systems/` | `Engineering Hub.md`, `Antigravity Agent Infrastructure.md`, `Git Workflow (Antigravity).md`, `Workspace Organization.md`, `Notion MCP Setup.md`, `SDD & AI Learning Reference.md` |
| `30 - Academic (PUC Minas)/` | `Academic Hub.md`, currículo, metodologia, roteiros de estudo e notas de disciplinas |
| `40 - Projects/` | `Projects Hub.md`, `Active/` e `Concluded/` (documentação técnica de projetos) |
| `50 - Personal/` | `Personal Hub.md`, `Hobbies/Music/` e `Culture/` |
| `90 - Archive/` | `Archive Index.md`, snapshots históricos e ponteiros para backup externo |

Na dúvida, `python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py search` antes de criar nota nova — quase sempre já existe.

## No início da tarefa

1. `python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py read "00 - Meta/Home.md"` quando o tema for novo, ou ir direto à nota canônica do projeto. Na nota, ler o **corpo**: `outline` e as seções que a tarefa toca (`read --part`). O histórico (`## History` / `## Histórico`) só diz o que mudou e quando; o estado atual está no corpo (R29).
2. Ler o `AGENTS.md` do projeto.
3. Só então o código (R13). Se vault e `AGENTS.md` divergirem, **o vault é a referência** (R21): corrigir o outro e avisar quando a divergência mudar o que o usuário vai fazer.

## No fim da tarefa: escrever no corpo da nota (R29)

Escrever sem pedir permissão. O que registrar: arquitetura, decisão e o porquê, achado de investigação, onde algo sensível mora (nome da variável, nunca o valor), contexto relevante dado pelo usuário. Critério: **se ajudaria uma sessão futura a entender sem reler tudo, vai para o vault, no corpo da nota.**

O corpo (seções de arquitetura, fluxo, regras, decisões em vigor, estado atual) é a base de conhecimento; `## History` (ou `## Histórico` em vaults em português) só registra o que mudou e quando.

1. `python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py outline "<nota>"` e achar a seção do corpo a que o fato pertence (a mais específica). Ler a seção: `python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py read "<nota>" --part "<seção>"`.
2. Reescrever a seção com o estado atual:
   `python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py patch "<nota>" --heading "<seção>" --mode replace --from secao.md`. O arquivo é o corpo da seção, sem a linha do título; o `replace` troca a seção inteira, **subseções incluídas**, então elas vão no arquivo também. Fato que mudou é corrigido onde está (sem deixar a versão antiga ao lado da nova); o que deixou de valer sai. Acréscimo a uma seção que continua valendo: `--mode append`. Título repetido na nota: `--heading "Pai::Filho"`.
3. Sem seção adequada: `python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py patch "<nota>" --heading "<seção nova>"` cria a seção no fim do corpo, antes do `## History` / `## Histórico`. Assunto grande e novo: nota nova (abaixo).
4. Só então, **uma** linha no `## History` (ou `## Histórico`), com data absoluta:
   `- 2026-11-05: <o que mudou> (section "<seção>"; commit <hash>)`. Nada que só exista ali: detalhe técnico, número, causa, decisão em vigor e procedimento ficam no corpo.
5. Antes de fechar: quem ler só o corpo fica sabendo de tudo o que a tarefa descobriu? Se precisar da seção de histórico para isso, faltou o passo 2.

- `write` sobrescreve a nota inteira: só para reestruturar a nota toda, depois de lê-la inteira.
- `append` grava no fim do arquivo, depois do histórico: não serve para conhecimento.
- Conectar com `[[wikilinks]]` (só o nome da nota, sem caminho). **Nota nova nunca fica órfã**: linkar a partir da nota-mapa da pasta.
- Frontmatter e tags controladas: no Main Vault, seguir `00 - Meta/Vault Conventions.md` (`type`, `status`, `updated`, `aliases`, `tags` hierárquicas nos namespaces controlados).
- Depois de mudança estrutural (nota criada, movida ou renomeada): `python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py links` e corrigir o que aparecer.

## Proibido no vault

- **Segredo de qualquer tipo** (R7): token, senha, chave, URL assinada. Registrar o **nome** da variável e onde ela mora.
- **Dado pessoal real de terceiros**: CPF, telefone, e-mail, nome de cliente. Exemplos usam dados fictícios.

## Fechamento

Dizer em uma linha quais notas foram lidas e quais foram alteradas, com as seções do corpo que mudaram. Sem nada a registrar, `Obsidian: nenhuma atualização necessária — <motivo>`.
