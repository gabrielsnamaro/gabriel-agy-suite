---
name: planejar
description: Investiga sem implementar e entrega um plano em markdown com códigos fixos — decisões D1, D2… (o usuário responde em lote), fases F1, F2… e verificações V1, V2… — com legenda no topo. Use quando ele pedir "faça um plano", "plano de refatoração", "implementation plan", "antes de implementar faça um estudo", "investigue e gere um plano de ação", "sugira melhorias (não implemente ainda)", "não implemente nesse prompt", ou quando um pedido grande chegar sem plano prévio. Também use ao receber as respostas às decisões ("D1: ... D2: ...") para atualizar o plano.
---

# Planejar antes de implementar

É o fluxo mais frequente do usuário: investigar → plano em markdown → ele responde as
decisões em lote → só então implementar. Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` (regras R1–R22,
alertas A1–A11) antes de começar.

**Esta skill não implementa nada.** Nem "só esse ajuste rápido". A implementação vem depois,
com pedido explícito ("pode prosseguir", "pode aplicar o plano").

## 1. Antes de investigar

1. Ler a nota canônica do vault e o `AGENTS.md` do subprojeto (R19). A seção "Espelho no
   Obsidian" de cada `AGENTS.md` diz qual é a nota.
2. Ler o código só depois, e só o que a documentação não cobrir ou contradisser.

## 2. Investigar

- Ler os arquivos relevantes **inteiros, uma vez** (R13). Sem janelas repetidas de 30 linhas,
  sem grep para reconfirmar o que já foi lido, sem arqueologia git sem motivo declarado.
- Investigação pedida pode ler o quanto precisar: R13 não é teto de leitura.
- Se uma dúvida depende do estado do ambiente (env cadastrada? domínio existe? property
  definida?), rodar o comando de leitura (R10) em vez de especular no plano.
- Nada de editar arquivo, rodar script com efeito, commitar ou publicar.

## 3. Escrever o plano

Arquivo: `PLANO_<tema>.md` na raiz do projeto, ou `docs/plano-<tema>.md` se o projeto já usa
esse padrão. **Nunca entra no stage** (R5) — conferir o
`.gitignore` e, se o padrão não estiver lá, dizer isso no fim.

```markdown
# Plano: <tema>

Status: aguardando decisões | aprovado | em execução | concluído

> Legenda: **D** = decisão pendente (responder em lote: `D1: … / D2: …`) · **F** = fase de
> execução, com critério de pronto · **V** = verificação que confere que uma fase ficou pronta.
> Marcadores de fase: `[mecânica]` (rename por script, scaffold, doc a partir de diff),
> `[checkpoint]` (parar depois dela), `[independente]` (pode rodar em paralelo).

## Contexto
O problema, com evidência: `arquivo:linha`, trecho de log, nota do vault.

## Decisões pendentes

### D1 — <pergunta em uma linha>
- Contexto: por que isso precisa ser decidido (2–3 linhas, suficientes para responder sem reler o plano)
- Opções: A) ... B) ...
- Recomendação: A, porque ...

## Alterações por módulo
| Arquivo (caminho completo) | Novo/Alterado/Removido | O que muda |

## Fases
- [ ] F1 — <título> (critério de pronto: ...)
- [ ] F2 [checkpoint] — <título> (critério de pronto: ...)

## Verificações
- [ ] V1 (F1) — <como conferir: comando exato, teste, ou o que o usuário observa e onde>
- [ ] V2 (F2) — ...

## Fora do escopo
O que foi considerado e deliberadamente não entra.

## Configuração necessária
Nomes de variáveis de ambiente e propriedades afetadas. **Só nomes, nunca valores** (R7).
```

Regras do plano:

- **Toda decisão D<n> é autossuficiente.** Se a decisão depende de um termo do domínio,
  defini-lo ali mesmo.
- **Códigos fixos: só `D`, `F` e `V`**, sempre com a legenda acima no topo do plano. Cada `V`
  diz qual `F` confere, entre parênteses. Nada de `Q1`, `C3`, `M5` ou código improvisado. Se o
  plano precisar de outra categoria (ex.: severidade), acrescentá-la à legenda com significado
  por extenso (R8).
- **Toda `F` tem ao menos uma `V`.** A `V` é concreta e executável: o comando, o teste, o passo
  com caminho absoluto ou o que o usuário deve observar e onde. "Testar se funciona" não é
  verificação. Mesmo sem testes automatizados (padrão), a `V` existe: é como o verificador (ou o
  usuário) confere a fase.
- **Testes automatizados não entram por padrão.** Incluir teste novo como parte de uma `F` só se
  o usuário pedir ou se a fase for arriscada, e nesse caso justificar. As `V` continuam
  existindo, como conferência e não como código de teste.
- **Alterações por módulo é obrigatório.** Citar cada módulo que vai ser criado, alterado ou
  removido com o resumo da mudança.

## 4. Responder no chat

Resumo curto (não repetir o plano inteiro) + as decisões numeradas, cada uma com uma frase de
contexto. Dizer o caminho do arquivo do plano. Terminar com os próximos passos (R22).

## 5. Quando as respostas chegarem

O usuário responde em lote: `D1: mover para o backend / D2: traduzir / D3: manter`.

1. Aplicar as respostas ao plano: em cada `D<n>`, acrescentar `- Resposta: …` com o texto do
   usuário. Depois mudar o `Status` para `aprovado`.
2. Se alguma resposta usar termo ambíguo ou trocado, aplicar o alerta A5 ou A7:
   confirmar em uma linha em vez de assumir.
3. Se uma resposta abrir decisão nova, acrescentar como `D<n+1>` em vez de decidir sozinho.
4. **Parar.** Implementar só com pedido explícito.

## 6. Registrar no vault

Pré-autorizado, sem perguntar (R21): na nota canônica do subprojeto, registrar **no corpo**
(R29) as decisões tomadas e o porquê, cada uma na seção que ela afeta, e o link e o status do
plano numa seção do trabalho em andamento (criada se não houver); no `## Histórico`, uma linha
curta com a data. O plano em si fica no disco, fora do git; o vault guarda a decisão e o porquê.

## Erros a não repetir

- Commitar o plano (aconteceu em 29/09 via `git add -A`).
- Implementar junto com o plano porque "era rápido".
- Atribuir ao usuário uma decisão que o modelo assumiu sozinho — se foi suposição, dizer que
  foi (A8).
- Plano com fase que o usuário não consegue executar ("não entendi o que é pra ser feito na
  fase 5"): cada `F` precisa de critério de pronto verificável e de `V` com, quando depender
  dele, comando exato e caminho absoluto (R8).
