---
name: organizar-arquivos
description: Analisa uma pasta e propõe o que descartar, mover e manter, com justificativa, sem alterar nada até o usuário aprovar o relatório — uma aprovação vale para o relatório inteiro, e a execução segue sem novas perguntas. Roda em modo MONO (pasta pequena, tudo na sessão) ou MULTI (pasta grande, classificação e execução em lotes por subagentes independentes, pós-execução em paralelo). Use quando ele pedir "organize essa pasta", "o que dá pra apagar aqui", "limpe o diretório", "faça um relatório do que tem nessa pasta".
---

# Organizar pasta, com aprovação única do relatório (mono ou multiagente)

> Subagentes: os agentes deste plugin, chamados pelo nome com `invoke_subagent`, sem passar
> `Model` (seção "Subagentes, modelos e hooks" das regras comuns).

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes.

**Nada é movido nem apagado antes da aprovação do relatório.** Mas a aprovação é **uma só**:
"pode executar" / "pode reorganizar" aprova todas as linhas Descartar e Mover, e a execução
segue até o fim sem perguntar item a item. A segurança vem do relatório (categoria "DECIDIR COM
USUÁRIO") e das travas da execução (§4), não de confirmações repetidas. Apagar é irreversível
(R16) e já houve pasta mantida de propósito que parecia duplicata.

## 0. Escolher o modo

| | 🟢 **MONO** | 🔵 **MULTI** |
|---|---|---|
| **Quando** | até **10 itens** no primeiro nível da pasta | **mais de 10 itens**, ou o usuário pedir "com agentes"/"multiagente" |
| **Levantar (§1)** | sessão principal | sessão principal (igual) |
| **Classificar (§2)** | sessão principal, item a item | subagentes `classificador-pastas` em paralelo, um por lote |
| **Relatório (§3)** | sessão principal | sessão principal consolida as fichas |
| **Aprovação** | uma, para o relatório inteiro | uma, para o relatório inteiro |
| **Executar (§4)** | sessão principal, em sequência | subagentes `executor-pastas` em paralelo, um por lote, independentes |
| **Pós-execução (§5)** | sessão principal, em sequência | `sincronizador-docs` + `sincronizador-vault` em paralelo |

- "Item" = cada arquivo ou subpasta do **primeiro nível** da pasta pedida.
- Na dúvida entre os dois (ex.: 9 itens, todos repositórios git), escolher MULTI.
- Acima de **32 itens** (4 lotes de 8): perguntar quais subpastas priorizar antes de seguir (R27).
- A **primeira linha da resposta** diz o modo: `Modo: MONO (7 itens)` ou
  `Modo: MULTI (23 itens, 3 lotes)`.

Seções marcadas com 🟢 valem só no MONO; com 🔵, só no MULTI. Sem marca, valem nos dois.

## 1. Levantar (sessão principal, sempre)

Esta etapa nunca é delegada: a deduplicação precisa ver tudo ao mesmo tempo, e subagentes não
se enxergam entre si.

- Listar com tamanho e data via script `python` no Windows (respeitando R23–R25) ou `ls -la`, `du -sh` no Linux, e identificar o que é repositório git
  (`.git` presente) — repositório tem histórico, pasta solta não tem.
- Montar o **inventário de identidade** de cada item: remote git, identificador de projeto,
  `name` do `package.json` / `pyproject.toml`, nome da pasta. Fazer o mesmo nas raízes onde costuma estar a
  cópia canônica (`~/Workspace/pessoal/` ou `~/AI_Workspace/` no Linux; `C:\projetos\` no Windows; ou raízes definidas por plugins complementares).
- Cruzar o inventário: mesmo remote ou mesmo projeto/nome = candidata a duplicata,
  com o caminho da outra cópia ao lado.
- Consultar o vault (R19): a pasta pode ter nota explicando por que existe. A nota
  `20 - Engineering & Systems/Workspace Organization.md` descreve a estrutura atual do workspace pessoal.

## 2. Classificar

### 🟢 MONO — na sessão principal

Para cada item, com o inventário em mãos: confirmar se a candidata a duplicata é de fato
duplicata (repositório git: commits não enviados com `git log @{u}..` e alterações com
`git status --short`), procurar credencial ou dado de cliente, e decidir a categoria do §3.

### 🔵 MULTI — subagentes `classificador-pastas` em paralelo

- Dividir os itens em **lotes de até 8**, agrupando o que tem o mesmo remote ou identificador no
  mesmo lote quando possível. Máximo de 4 lotes.
- Uma chamada de `invoke_subagent` por lote, todas em paralelo. Cada prompt leva:
  - caminho absoluto da pasta e a lista de itens do lote;
  - o **inventário de identidade completo** (todos os itens, não só os do lote) e as
    candidatas a duplicata já cruzadas no §1;
  - os destinos válidos de "Mover" (tabela do §3) e o pedido original do usuário.
- Cada subagente devolve uma ficha fixa por item (formato no arquivo do agente). A sessão
  principal **confere** as fichas: sugestão "Descartar" sem cópia canônica apontada, ou com
  commits não enviados, vira "DECIDIR COM USUÁRIO".

**Se o agente não aparecer** no `invoke_subagent`: criá-lo com `define_subagent` a partir de `~/.gemini/config/plugins/gabriel-agy-suite/agents/<nome>.md`, com o corpo do arquivo como prompt, o mesmo `model` do frontmatter e `EnableWriteTools: true` se ele grava arquivos ou altera o disco (`implementador`, `sincronizador-docs`, `executor-pastas`), e chamar de novo. Mesmo conteúdo, mesmo nível: só muda a forma de carregar.

## 3. Relatório em três categorias (sessão principal, sempre)

| Categoria | Critério |
|---|---|
| **Descartar** | duplicata confirmada de algo canônico, artefato gerado, download antigo já aplicado |
| **Mover** | tem valor mas não pertence ali — vai para a pasta de arquivo/sandbox adequada (`C:\projetos\Experimentos_e_Sandbox\`, setor `90 - Archive`, ou pasta do contexto certo) |
| **Manter** | em uso, ou mantido de propósito |

Cada linha com: caminho, tamanho, data, **motivo em uma frase** e, quando for duplicata, onde
está a versão canônica. Como a aprovação é única, na dúvida entre Descartar e Mover, propor
**Mover**.

Marcar como **DECIDIR COM USUÁRIO** o que não dá para decidir sozinho: pasta sem git cujo
conteúdo não existe em outro lugar, credencial sem cópia confirmada, arquivo com dado de
cliente, repositório com commits não enviados. Esses itens ficam **fora** da aprovação única:
não têm ação proposta, e só entram na execução se o usuário disser o que fazer com eles.

No MULTI, o relatório é **um só**, consolidado — não uma tabela por lote.

Fechar o relatório com uma linha só: `Responda "pode executar" para aplicar todas as linhas
Descartar e Mover (ou "pode executar, menos X, Y").`

## 4. Executar, depois da aprovação única

A aprovação vale para todas as linhas Descartar e Mover, menos as que o usuário excluir. A
partir daí **não se pergunta mais nada**: item que encontrar algo inesperado é **pulado** e
aparece no relatório final; os demais seguem.

**Travas (valem para quem executar, sessão ou subagente):**
- Só os caminhos aprovados. Nunca apagar a pasta-mãe, nunca `sudo`, nunca sobrescrever destino
  que já existe (`mv -n`; destino ocupado → pular).
- Imediatamente antes de agir num repositório git, conferir de novo `git status --short` e
  `git log @{u}..`: se apareceu alteração ou commit não enviado desde a classificação, pular.
- **Ciclo de backup efêmero, purga e liberação definitiva (arquivos/pastas sem git):** o backup no scratchpad é **efêmero e transitório**, servindo apenas como salvaguarda imediata entre a remoção da origem e a validação do usuário no mesmo diálogo — nunca deve permanecer retido indefinidamente ocupando espaço:
  1. **Execução segura da exclusão:** antes de apagar qualquer coisa que não esteja inteira num remote, criar o pacote de segurança (`.zip` ou `<backup>/<nome>.tar.gz` conferido com `tar -tzf`) no scratchpad da sessão (`<appDataDir>\brain\<conversation-id>\scratch\`), informar onde está e apagar os arquivos/pastas aprovados do diretório de origem (se o backup falhar, não apagar/pular). `<backup>` = pasta `scratch/organizar-<data>/` do diretório de artefatos da sessão.
  2. **Gatilho imediato nos "Próximos Passos" (R22):** logo após o relatório final da execução (MONO ou MULTI), incluir explicitamente nos **Próximos Passos** o pedido de confirmação para a **exclusão permanente do backup temporário**, exibindo o tamanho do backup e quanto espaço em disco será liberado definitivamente ao purgá-lo (ex.: *"1. Você: Confirmar se já verificou a limpeza e autoriza a exclusão definitiva do backup temporário de 2,7 MB do scratchpad para liberação total do espaço em disco."*).
  3. **Purga definitiva do scratchpad:** no turno seguinte, assim que o usuário responder confirmando (ex.: *"pode apagar o backup"*, *"sim, confirmação dada"*), apagar o arquivo do scratchpad e reportar a liberação total do espaço em disco.
- Credencial nunca é aberta nem impressa (R7).

### 🟢 MONO — na sessão principal

Executar os itens aprovados em sequência, com as travas acima.

### 🔵 MULTI — subagentes `executor-pastas` em paralelo

- Antes de disparar, a sessão principal confere que **nenhum destino se repete** entre lotes
  (dois itens indo para o mesmo caminho). Conflito → o item vai para DECIDIR COM USUÁRIO.
- Um `executor-pastas` por lote (os mesmos lotes do §2, só com os itens aprovados), todos em
  paralelo. Cada prompt leva: a lista `caminho → Descartar | Mover → destino absoluto`, o
  caminho `<backup>` e as fichas do §2 daqueles itens (para comparar o estado do git).
- Os lotes são disjuntos, então os executores não dependem uns dos outros nem da sessão: cada
  um termina o seu lote e devolve `FEITO`/`PULADO` por item.
- A sessão principal consolida tudo num relatório final: feito, pulado (com motivo) e onde
  ficaram os backups.

## 5. Pós-execução: referências e vault

Roda logo depois da execução, sem nova pergunta, e só sobre o que foi de fato **FEITO**.
Pasta que sai do disco mas continua citada vira documentação mentirosa. Antes de disparar,
a sessão principal procura os lugares que citam os caminhos antigos (`AGENTS.md`, `README.md`,
scripts) e monta a lista `caminho antigo → caminho novo | removido`.

### 🟢 MONO — na sessão principal

Corrigir as citações em `AGENTS.md`/`README.md`, ajustar scripts que apontam para o caminho
antigo e registrar no vault (R21): o que saiu, para onde foi e quando.

### 🔵 MULTI — subagentes em paralelo

| Agente | Quantos | Prompt leva |
|---|---|---|
| `sincronizador-docs` | um por repositório que cita caminho antigo | caminho do repositório, a lista `antigo → novo`, "atualizar só as citações desses caminhos" |
| `sincronizador-vault` | um | a nota de organização do workspace (§1) como nota canônica, a lista `antigo → novo` e a data |

Scripts que apontam para o caminho antigo são código: a sessão principal corrige, não os
subagentes. Depois, revisar o diff dos `AGENTS.md`/`README.md` e desfazer o que saiu do escopo.

## Cuidado específico

Credencial (`client_secret_*.json`, `token.json`, `.env`) não é "arquivo solto": antes de
sugerir descarte, verificar se o valor existe em outro lugar — sem imprimir o valor (R7). Se
não existir cópia, é a única via e descartar quebra algo. No MULTI, o subagente só **aponta**
o arquivo sensível; a verificação da cópia é da sessão principal.
