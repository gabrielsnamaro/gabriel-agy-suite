---
name: implementar-plano
description: Executa um plano já aprovado (feito pela skill planejar) sem parar enquanto a próxima tarefa for do agente — a sessão principal quebra cada fase em microtarefas com arquivos exclusivos, delega cada uma a um subagente implementador num modelo mais fraco (Gemini 3.8 Flash), em paralelo, integra, passa um verificador independente e faz um commit local por fase — e para só quando a próxima tarefa depender do usuário (decisão nova, efeito externo, ação dele). Use quando o usuário disser "pode prosseguir", "pode aplicar o plano", "implemente a F2" / "implemente a fase 2", "execute o plano", "pode aplicar a estrutura definida pelo markdown", depois de um plano aprovado.
---

# Implementar plano aprovado (microtarefas delegadas)

> Subagentes: os agentes deste plugin, chamados pelo nome com `invoke_subagent`, sem passar
> `Model` (seção "Subagentes, modelos e hooks" das regras comuns).

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes. Esta skill é a continuação da
`planejar`: ela **não** decide o que fazer, executa o que o plano diz e o usuário aprovou.

**Divisão do trabalho (pedido do usuário, 2026-10-26):** a sessão principal **pensa** — lê o
plano e o código, quebra a fase, integra e decide. Quem **escreve o código** são subagentes
`implementador` num modelo mais fraco (nível `flash`, que já vem no arquivo do agente), um por microtarefa. O `verificador` também roda em nível `flash` (sem `inherit`, para não herdar modelos de alto custo como Neon/Argon). Se a sessão principal estiver num modelo leve, alertar na primeira linha:
"recomendo o Gemini 4 Argon para orquestrar a implementação". É um alerta, não uma trava.

**Laço:** enquanto a próxima tarefa for do agente, seguir sem perguntar "posso continuar?".
Parar só quando ela depender do usuário (seção 5).

## 1. Pré-condições (sessão principal)

1. **Achar o plano:** `PLANO_*.md` na raiz ou `docs/plano-*.md`. Se houver mais de um ativo e o
   pedido não disser qual, aplicar o alerta A3: perguntar qual, com a lista.
2. **Conferir o status:**
   - `aprovado` ou `em execução`: seguir;
   - `aguardando decisões`: **parar** e listar as decisões `D<n>` ainda sem resposta;
   - `concluído`: dizer isso e não reexecutar.
3. **Ler o plano inteiro**: decisões tomadas (`D<n>` com `Resposta:`), alterações por módulo,
   fases (`F<n>`), verificações (`V<n> (F<n>)`), fora do escopo, configuração. Plano antigo sem
   esses códigos (com "Fase N" por extenso) também serve: tratar "Fase N" como `F<n>` e, se
   faltarem verificações, derivar a `V` do critério de pronto e dizer que derivou.
4. **Escopo da execução:**
   - "implemente a F2" / "implemente a fase 2": só essa fase;
   - "pode prosseguir" / "execute o plano": as fases pendentes, em ordem, até a próxima tarefa
     depender do usuário (seção 5);
   - se a fase pedida depende de outra ainda pendente, avisar antes de começar.
5. **Working tree limpo** para os arquivos do plano: se houver mudança de outra sessão nesses
   arquivos, listar e perguntar (R5).

## 2. Para cada fase

### 2a. Quebrar em microtarefas (sessão principal)

Ler a `F<n>`, as decisões que a afetam, as `V` dela e os arquivos que ela toca (inteiros, R13) e
montar as microtarefas `F<n>.<m>` (F2.1 = microtarefa 1 da F2):

- **Arquivos exclusivos:** cada microtarefa recebe a lista fechada dos arquivos que pode criar,
  alterar ou apagar. Duas microtarefas da mesma onda **nunca** escrevem o mesmo arquivo. Ler,
  qualquer uma pode ler tudo.
- **Arquivo disputado** (registro central, módulo de config, catálogo, índice de exports): fica com
  uma microtarefa só, numa onda seguinte, ou com a sessão principal na integração (2c).
- **Contrato antes do código:** se uma microtarefa usa o que outra cria (função, classe,
  constante, campo, rota), a sessão principal fixa o contrato (nome, assinatura, formato) e o
  põe nas duas, para rodarem em paralelo. Sem contrato fixável, vão em ondas: a que consome,
  depois.
- **Tamanho para modelo mais fraco:** uma responsabilidade, poucos arquivos (em geral até 3),
  objetivo e critério de aceite verificáveis, nenhuma escolha de projeto em aberto. Se a
  microtarefa exigir uma decisão que o plano não toma, ela não é microtarefa: vira `D<n+1>`.
- **Teste novo** vai na microtarefa do código que ele testa, ou numa própria, com o arquivo de
  teste exclusivo. **Documentação** (`AGENTS.md`, README, vault) não vira microtarefa: é do fim
  do plano (seção 6).
- Fase pequena (1 ou 2 arquivos) vira uma microtarefa só, e continua delegada.

Registrar a quebra no plano, embaixo da fase, uma linha por microtarefa:
`- [ ] F<n>.<m> — <objetivo> — arquivos: <lista> — onda <k>`. Serve para retomar a execução se
ela for interrompida. A legenda do plano ganha "F<n>.<m> = microtarefa m da F<n>" (R8).

### 2b. Delegar (uma onda por vez)

Cada onda com **várias chamadas de `invoke_subagent` em paralelo**, uma por microtarefa, todas para o agente `implementador` (sem passar `Model`: o nível `flash` vem no arquivo dele). O prompt é um pacote completo,
porque o subagente não vê a conversa:
- caminho absoluto do repositório e do plano;
- id e objetivo da microtarefa e o critério de aceite;
- **arquivos exclusivos** (só esses podem ser escritos) e os arquivos de contexto que vale ler;
- contratos que ela cria ou consome, com nome e assinatura;
- o trecho da `F<n>` e as decisões `D<n>` que a afetam, com a resposta;
- convenções do projeto que pesam nela (camadas, config, padrão de erro/log e restrições do `AGENTS.md`);
- problemas apontados numa rodada anterior, se houver.

As microtarefas rodam no mesmo working tree: é a exclusividade dos arquivos que evita conflito.
Durante a onda nenhuma roda a suíte ou o build do projeto inteiro nem linters globais, porque os
outros arquivos podem estar pela metade: só a checagem de sintaxe dos próprios arquivos.

**Fase mecânica** (`F<n> [mecânica]`: rename por script, scaffold por modelo): o mesmo `implementador` (nível `flash`) serve. Dado exato continua sendo transformado só por ferramenta (R6).

### 2c. Integrar a onda (sessão principal)

1. Conferir que cada microtarefa só escreveu nos arquivos dela: `git status --short` e
   `git diff --name-only` contra as listas. Arquivo fora da lista: desfazer e reatribuir (R2).
2. Ler os diffs e conferir os contratos entre as microtarefas.
3. Fazer as edições de integração que ficaram com a sessão principal (arquivo disputado).
4. Rodar uma vez as checagens rápidas do projeto, agora com a onda inteira: testes, lint e build se houver (R15).
5. Microtarefa que voltou com erro ou incompleta: reescrever a especificação (mais precisa, ou
   dividida) e delegar de novo, ainda no modelo mais fraco. **Segunda falha da mesma
   microtarefa:** o problema é a especificação ou falta decisão; parar e mostrar ao usuário, ou
   abrir `D<n+1>`. FORA DA LISTA de um implementador: decidir se a mudança entra noutra
   microtarefa ou na integração.
6. Próxima onda, até acabar a fase.

### 2d. Verificar a fase

Disparar o subagente `verificador` (nível `flash`, sem `inherit`), que **não viu a implementação**, com: repositório,
arquivos alterados (todas as microtarefas mais a integração), pedido original do usuário,
critério de pronto da `F<n>` e **as `V` dessa fase**, que ele executa ou confere uma a uma. A `V`
que depende do usuário (rodar passo manual em painel/editor externo, olhar uma tela) volta como "não
verificado", com o passo exato para o usuário fazer.

**A conferência é básica e de nível baixo.** Vale para o verificador, para os implementadores e para a
integração: testes, build, leitura do diff contra o pedido e, no máximo, uma checagem rápida de
dado quando a `V` for sobre dado. Nada de simulação de navegador, harness, servidor de teste,
varredura completa de dados ou repetição com variações, e o prompt da sessão principal não pede
isso. O que depende de tela ou de login vai como "não verificado" para conferência manual ou QA.

### 2e. Decidir (sessão principal)

| Resultado | Ação |
|---|---|
| implementador trouxe **DECISÃO NOVA** | **parar**. Acrescentar ao plano como `D<n+1>` (contexto, opções, recomendação), status `aguardando decisões`, e perguntar ao usuário |
| verificador = **BLOQUEAR** | transformar os problemas em microtarefas de correção (arquivos exclusivos, modelo mais fraco), integrar e verificar de novo. **No máximo 2 rodadas de verificação por fase**: se ainda bloquear, parar e mostrar ao usuário o que falta, sem insistir |
| **PRONTO COM RESSALVAS** | seguir, registrando as ressalvas no plano, na própria fase |
| **PRONTO** | seguir |

**Problema que já existia antes da fase** (o comportamento era o mesmo antes do diff) não gera
rodada nova nem conta como BLOQUEAR: registrar como ressalva e avisar o usuário. Se a correção for
necessária para cumprir o critério de pronto, vira `D<n+1>`.

### 2f. Registrar a fase

1. Marcar `[x]` as microtarefas, a `F<n>` e as `V` que passaram, anotando o resultado na linha
   da `V` (✅, ou ⚠️ com a ressalva). Status `em execução`. O plano continua **fora do stage**.
2. **Um commit local por fase (R4 / D3):** stage explícito só dos arquivos da fase, que são a união das
   microtarefas e da integração (R5). Como as escritas de código dos subagentes `implementador` gravam
   direto no disco em background, o commit local roda normalmente; porém, se a sessão principal tiver
   editado algum arquivo rastreado via ferramentas da IDE na integração (2c), aguardar o "Aceitar alterações"
   do usuário antes do `git add`/`git commit`. Mensagem em português `tipo(escopo): resumo` com "F<n> do
   plano <tema>" no corpo (R20), mais a linha de atribuição pedida pelo ambiente.
3. Uma linha de progresso ao usuário:
   `F<n> ✅ — <resumo> — <k> microtarefas — V: <n>/<total> ok — commit <hash>`.
4. Seguir para a próxima fase sem perguntar, se ela for do agente (seção 5).

## 3. Se o agente não aparecer

Agente que o `invoke_subagent` não encontra: criá-lo com `define_subagent` a partir de `~/.gemini/config/plugins/gabriel-agy-suite/agents/<nome>.md`, com o corpo do arquivo como prompt, o mesmo `model` do frontmatter (`flash` no implementador e no verificador; nunca `inherit`) e `EnableWriteTools: true` no implementador, e chamar de novo.

## 4. Paralelismo

- **Dentro da fase:** as microtarefas de uma onda rodam em paralelo (seção 2).
- **Entre fases:** em sequência. Exceção: fases marcadas `[independente]` no plano, com
  arquivos disjuntos e sem decisão pendente, podem ter as microtarefas nas mesmas ondas, sem
  worktree, porque os arquivos já são exclusivos. Cada fase continua com a sua verificação e o
  seu commit.

## 5. Onde parar: a próxima tarefa depende do usuário

Parar e devolver ao usuário quando a próxima tarefa for:
- **decisão nova** (`D<n+1>`): o plano não cobre, ou um implementador trouxe DECISÃO NOVA;
- **efeito externo** previsto no plano: deploy, `git push`, migração, escrita em banco de produção ou envio
  real de e-mail/mensagem. Perguntar (R4, R16);
- **ação dele** da qual a fase seguinte depende: cadastrar variável secreta, reimplantar serviço,
  conferir uma tela, liberar acesso ou rodar passo manual em painel externo. Se a fase
  seguinte não depende dela, anotar como pendência dele e seguir;
- `F<n> [checkpoint]` no plano;
- verificação que ainda bloqueia depois de 2 rodadas, ou microtarefa que falhou duas vezes.

Não perguntar "posso seguir para a F<n+1>?" entre fases, por maior que seja o plano: a linha de
progresso (2f) basta, e o usuário interrompe quando quiser.

## 6. Fim do plano

1. Disparar em paralelo o `sincronizador-docs` (`AGENTS.md`/README) e o `sincronizador-vault`
   (corpo da nota canônica com o estado que o plano deixou e as decisões em vigor, e uma linha
   no `## Histórico` com o link do plano; R21 e R29, sem pedir).
2. Commit local das mudanças de documentação que vão para o git (R5). Como as alterações vêm do
   `sincronizador-docs` direto em disco, o commit local roda normalmente; se a sessão principal tiver
   editado documentação diretamente via ferramentas da IDE no turno, aguardar o "Aceitar alterações"
   do usuário antes de commitar (R4 / D3).
3. Status do plano: `concluído`. Sugerir apagar o plano ("pode apagar planos obsoletos"), sem
   apagar sozinho.
4. Resposta ao usuário:
   - tabela de fases (`F<n>`, ✅/⚠️, microtarefas, `V` ok/total, commit);
   - ressalvas;
   - o que ficou fora;
   - o que depende dele: `V` que ficaram para ele conferir, variáveis/segredos a cadastrar e
     passos manuais em ambiente externo — com caminho absoluto e comando exato (R8);
   - a pergunta sobre push e deploy;
   - os próximos passos (R22).

## Erros a não repetir

- Implementar plano sem status `aprovado` porque o usuário disse "sim" a outra coisa (A3).
- Decidir sozinho o que o plano não cobre. Vira `D<n+1>` (A8).
- Declarar fase pronta sem o verificador ter rodado (R9).
- Subir para produção no meio do plano.
- Duas microtarefas da mesma onda escrevendo o mesmo arquivo.
- Especificação vaga para o modelo mais fraco ("decida como fazer"): gera retrabalho. Quem
  decide é a sessão principal, antes de delegar.
- Escrever o código da microtarefa na própria sessão principal "porque é rápido": quem escreve é
  o implementador (pedido do usuário). Só as edições de integração (2c) ficam com ela.
- Conferência desproporcional: nunca transformar a verificação básica (2d) em simulação de
  navegador, varredura massiva de dados ou múltiplas rodadas por problemas anteriores à fase.
