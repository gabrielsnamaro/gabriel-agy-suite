---
name: proximos-passos
description: Retoma o trabalho mostrando o que já foi feito, o que falta comigo e o que depende do usuário. Use quando ele perguntar "quais são os passos faltantes do plano", "o que falta", "onde paramos", "próximos passos", "o que falta para finalizar", "os planos indicam mais alguma tarefa?", ou abrir a sessão com "bom dia" sem outro pedido.
---

# Retomar de onde parou

O usuário abre sessão perguntando isso com frequência (três vezes só em 01/10, duas em
sessões diferentes no mesmo minuto). Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes.

**Esta skill não implementa nada.** Ela responde e oferece a próxima ação em uma linha.

## 1. Juntar o estado

Em paralelo, sem fatiar leitura (R13):

| Fonte | Como |
|---|---|
| Planos ativos | `PLANO_*.md` na raiz e `docs/plano-*.md`, com `Status` diferente de `concluído` |
| Vault | nota canônica do subprojeto (seção "Espelho no Obsidian" do `AGENTS.md`): o corpo (estado atual, pendências) e o `## Histórico` só para ver o que mudou por último (R29) |
| Git | `git log --oneline -20` e `git status --short` |
| Pendências do plugin | `~/Workspace/pessoal/gabriel-agy-suite/README.md` ou `~/AI_Workspace/gabriel-agy-suite/README.md` (Linux) ou `C:\projetos\Projetos_Pessoais\gabriel-agy-suite\README.md` (Windows), se a pergunta for sobre a infraestrutura de agentes |

Nos planos, contar `F<n>` feitas/pendentes, `V<n>` ainda não conferidas e `D<n>` sem resposta,
usando os mesmos códigos na resposta (com a legenda numa linha, se o usuário não estiver no
plano). Se o plano marca uma fase como pendente mas o git mostra que ela foi feita, marcar como
feita e dizer que o plano estava desatualizado (R9).

## 2. Responder em três blocos

Curto. Sem repetir o plano inteiro.

```
**Feito** — o que já está concluído (1 linha por item, com o commit quando ajudar)

**Pendente comigo** — o que posso fazer agora, em ordem

**Pendente com você** — o que depende do usuário: envs, validação, deploy, decisões
```

Regras do bloco "Pendente com você":

- Comando exato, faltando só o valor secreto (R7): `npx vercel env add NOME production`.
- Nome completo de env, arquivo e função. Nunca abreviar com `*` nem citar arquivo sem caminho completo (R8).
- Se for ação manual em painel ou editor externo, dizer o caminho absoluto e o nome exato do item/função a rodar (R8, R17).

## 3. Fechar

- Oferecer a próxima ação em uma linha ("quer que eu comece pela fase 3?"), sem executar.
- Se encontrar plano com todas as fases marcadas, sugerir apagá-lo (o usuário já disse "pode
  apagar planos obsoletos") — **sugerir**, não apagar.
- Se não houver plano ativo nenhum, dizer isso e listar o que o git e o vault mostram como
  trabalho em aberto (branch não mergeada, mudança não commitada, pendência registrada).
- Terminar com os próximos passos (R22) — aqui eles são o próprio corpo da resposta.

## Vault

Pré-autorizado (R21), mas normalmente não há o que escrever: esta skill lê. Se durante a
retomada descobrir que o vault está desatualizado em relação ao git (fase concluída não
registrada), corrigir a nota e dizer que corrigiu. Senão, fechar com
`Obsidian: nenhuma atualização necessária — só leitura`.
