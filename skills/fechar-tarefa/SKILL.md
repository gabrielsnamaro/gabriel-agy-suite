---
name: fechar-tarefa
description: Fecha uma tarefa de código com quatro subagentes em paralelo — segredos, verificação (testes/checagens), documentação do repositório e vault Obsidian — e depois faz um único commit local em português, perguntando antes de qualquer push ou deploy. Use quando o usuário disser "fecha a tarefa", "finaliza", "atualiza a doc e commita", "audite, atualize o obsidian e suba", "usando agentes diferentes…", ou ao terminar uma implementação.
---

# Fechar tarefa (multiagente)

> Subagentes: os agentes deste plugin, chamados pelo nome com `invoke_subagent`, sem passar
> `Model` (seção "Subagentes, modelos e hooks" das regras comuns).

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes. Esta skill substitui o pipeline que o
usuário pedia item por item: testes → `AGENTS.md` → Obsidian → commit → push só quando pedido.

**Quem orquestra é a sessão principal** (o modelo escolhido com `/model` ou `agy --model`). Se a sessão estiver
num modelo leve e a mudança tocar regra de negócio ou dado de produção, alertar na primeira
linha: "recomendo o Gemini 4 Argon para fechar esta tarefa". É um alerta, não uma trava.

## 1. Coletar (sessão principal)

No repositório da tarefa:

```bash
git status --short
git diff --stat; git diff --cached --stat
```

- Montar a **lista de arquivos desta tarefa**. Se houver mudança de **outra sessão** no
  working tree (arquivo que esta tarefa não tocou), listar e **perguntar** antes de incluir (R5).
  Em 29/09 um `git add -A` misturou 28 arquivos de outras sessões num commit.
- Resumir em 2–3 linhas o que mudou e por quê. Esse resumo vai para todos os subagentes, que
  **não veem a conversa**.

## 2. Disparar os quatro subagentes em paralelo

Quatro chamadas de `invoke_subagent` em paralelo. Cada prompt leva: caminho absoluto
do repositório, a lista de arquivos, o resumo do que mudou e o pedido original do usuário.

| Agente | Nível do modelo | O que devolve |
|---|---|---|
| `revisor-segredos` | `flash` | `VEREDITO: LIMPO \| BLOQUEAR` + achados sem valor |
| `verificador` | `flash` | `VEREDITO: PRONTO \| PRONTO COM RESSALVAS \| BLOQUEAR` + checagens rodadas |
| `sincronizador-docs` | `flash` | arquivos de documentação alterados (já aplicados) |
| `sincronizador-vault` | `flash` | notas do vault alteradas (R21: sem pedir) |

**Se o agente não aparecer** no `invoke_subagent`: criá-lo com `define_subagent` a partir de `~/.gemini/config/plugins/gabriel-agy-suite/agents/<nome>.md`, com o corpo do arquivo como prompt, o mesmo `model` do frontmatter e `EnableWriteTools: true` se ele grava arquivos (`implementador`, `sincronizador-docs`), e chamar de novo. Mesmo conteúdo, mesmo nível: só muda a forma de carregar.

Os subagentes são disparados **de verdade**, não simulados na própria sessão. Em 29/09 o usuário
pediu "agentes diferentes" e a segurança foi feita inline, o que ele não pediu.

## 3. Consolidar (sessão principal)

| Situação | Ação |
|---|---|
| `revisor-segredos` = BLOQUEAR | **parar**. Mostrar `arquivo:linha` e regra, sem valor. Não commitar |
| `verificador` = BLOQUEAR | **parar**. Mostrar os problemas. Corrigir só se o usuário pedir |
| PRONTO COM RESSALVAS | seguir, listando as ressalvas na resposta |
| docs e vault | revisar os patches aplicados (diff). Se um subagente mexeu fora do escopo, desfazer. No vault, conferir que o que a tarefa descobriu está no **corpo** da nota (R29); se foi só para o `## Histórico`, devolver ao `sincronizador-vault` |

A decisão de bloquear é **sempre da sessão principal**, com base nos vereditos. Subagente
nenhum commita, faz push ou decide sozinho.

## 4. Commit local

- **Buffer da IDE vs. subagentes (R4 / D3):** se a sessão principal editou arquivos diretamente via ferramentas da IDE (`edit_file`, `write_file`) no turno atual, **não commitar neste turno** — apresentar o relatório/verificações ao usuário e aguardar ele clicar em "Aceitar alterações" antes de rodar `git add`/`git commit`. Se as edições vierem exclusivamente de subagentes em background (já gravadas em disco) ou se o usuário já tiver aceitado as alterações e pedido o fechamento/commit sem novas edições diretas no turno, prosseguir com o commit local.
- Stage **explícito**, arquivo por arquivo, só os desta tarefa (R5). Nunca `git add -A`/`git add .`.
- Nunca no stage: `PLANO_*.md`, `docs/plano-*.md`, `AGENTS.md` quando estiver no
  `.gitignore` do projeto, `.env`, dumps de dados.
- Antes do commit, `git status --short` para conferir o que entrou.
- Mensagem em português: `tipo(escopo): resumo` + corpo com o quê e o porquê (R20) + a linha de
  atribuição pedida pelo ambiente.
- **Um** commit local por tarefa.

## 5. Perguntar sobre efeitos externos

Terminar perguntando, sem executar: "quer `git push`? deploy?" (R4).

- Deploy em ambiente remoto: seguir a skill `deploy` (ou o runbook de plugin complementar aplicável ao projeto).

## 6. Resposta ao usuário

Curta, numa tabela, uma linha por subagente: ✅/⚠️/❌ + uma frase. Depois:
- o hash do commit;
- as notas do vault e os arquivos de documentação alterados;
- a pergunta sobre push e deploy;
- os próximos passos (R22).

## Erros a não repetir

- Commitar planos ou trabalho de outra sessão (R5).
- Dizer "testado" sem o verificador ter rodado (R9).
- Pular o vault porque "a mudança é pequena": quando o projeto tiver nota canônica, atualizar sempre (R21).
