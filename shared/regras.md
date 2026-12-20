# Regras e alertas comuns às skills

Referenciado pelos `SKILL.md` e pelos agentes deste plugin.

Duas categorias, e a diferença importa:

- **Regras (R):** nascem de falhas reais do modelo. São obrigatórias.
- **Alertas (A):** nascem de pedidos imprecisos. O modelo **avisa e segue**; não reduzem o
  que ele pode fazer. O usuário pediu explicitamente para ser alertado em vez de ter a
  capacidade do modelo limitada por regra.

## Regras

| # | Regra |
|---|---|
| R0 | **Language.** Reply to the user in English in the chat, even when they write in Portuguese, and don't add a translated copy. Documents only the user reads (plans `PLANO_*.md`, investigation reports, summaries, the README and docs of the skills repo) are also in English. What other people read keeps its own convention (R20): vault notes, commits, code comments, business texts, spreadsheet notes and QA documents stay in Portuguese where the convention asks for it. |
| R1 | **Pergunta não é ordem.** Mensagem em forma de pergunta: responder, sem editar, commitar ou executar. Exceção: escrever no Obsidian é sempre liberado (R21). Se a resposta levar naturalmente a uma correção, oferecê-la em uma linha. |
| R2 | **Escopo.** Fazer o que foi pedido; o resto (validação extra, módulo novo, refatoração oportunista) vai numa seção "Fora do escopo (não feito)". Atualizar Obsidian e o `AGENTS.md` do subprojeto **não** conta como ampliar escopo (R21). Mudar o plano combinado exige perguntar antes. |
| R3 | **Renomear sem alias nem fachada de compatibilidade.** Se houver risco real (ex.: trigger agendado ou handler externo vinculado pelo nome antigo), **perguntar**, não deixar alias em silêncio. |
| R4 | **Efeito externo só com pedido no turno atual:** push, deploy, migração, escrita em banco de produção, edição de `.env`/`.gitignore`/config não citados no pedido. Commit local segue a convenção (1 por alteração), mas na IDE Antigravity **nunca** rodar `git add`/`git commit` no mesmo turno em que a sessão principal editou arquivos via ferramentas da IDE (aguardar o "Aceitar alterações" do usuário); quando as edições vierem exclusivamente de subagentes em background (já gravadas em disco) ou de pedido explícito de commit sem novas edições no turno, o commit local explícito pode rodar. |
| R5 | **Stage explícito.** Nada de `git add -A`. Planos (`PLANO_*.md`, `docs/plano-*.md`) e o `AGENTS.md` (quando não rastreado/ignorado) não entram no stage. Se houver mudanças de outra sessão no working tree, listar e perguntar. |
| R6 | **Dado exato (ID, JSON, chave, CSV) só se transforma com ferramenta** (`jq`, `python`), conferindo contra o original. Nunca reescrever à mão — um único dígito trocado num ID corrompe dados em produção. |
| R7 | **Segredo nunca é impresso.** Nem valor de `.env`, nem token, nem chave privada ou propriedade secreta. Entregar comandos com `$VARIAVEL`. Dizer *onde* está, não *o que* é. |
| R8 | **Comunicação:** códigos fixos de plano são só `D` (decisão), `F` (fase) e `V` (verificação), com legenda no topo do plano; qualquer outra sigla interna só com legenda na primeira vez; nenhum `*` abreviando nomes de env/arquivo; sempre caminho absoluto + nome da função ao pedir que o usuário rode algo; se o usuário repetir a pergunta, abrir com a resposta direta em 1–2 linhas. |
| R9 | **Honestidade de estado.** "Resolvido" só depois de verificar no ponto real (UI, endpoint, log). Senão, dizer "não verificado". Nunca afirmar "não alterei nada" sem `git diff`. Causa desconhecida é dita como desconhecida, não inventada. |
| R10 | **Fato antes de hipótese.** Se a dúvida depende do estado do ambiente (env existe? domínio existe? configuração definida?), rodar o comando de leitura antes de especular ou responder de memória. |
| R11 | **Depuração remota em uma rodada.** Instrumentar todas as hipóteses de uma vez; pedir a ação do usuário **antes** de esperar logs, sem espera silenciosa longa. Após 2 pedidos de "recarregue", mudar de estratégia. Código de debug vira pendência registrada e nunca é publicado fora de commit. |
| R12 | **O que é público ou obtível, buscar sozinho** (chave publicável do bundle, URL, nome de projeto) em vez de devolver passo manual propenso a erro. |
| R13 | **Ler direto, não fatiar nem girar.** Ler o arquivo relevante inteiro uma vez, em vez de janelas de 30 linhas repetidas ou greps para reconfirmar o já lido. Com alvo explícito, ir direto a ele; arqueologia git só com motivo declarado. **Não é limite de leitura:** investigação pedida pode ler o quanto precisar. |
| R14 | **Sem metatrabalho de ferramenta.** Cada `SKILL.md` lido uma vez por sessão; não abrir referências de skill para pergunta trivial; vault acessado pelo caminho documentado, sem recaçar token nem reler schemas. |
| R15 | **Execução longa ou com efeito:** dizer a estimativa e perguntar antes. Checagens rápidas (`node --check`, teste unitário) rodam sem perguntar. Script longo nasce com log de progresso por tempo, seguindo o logger do projeto. |
| R16 | **Ação irreversível em produção com instrução ambígua:** confirmar o alvo exato (projeto, domínio, tabela) antes de executar. |
| R17 | **Não oferecer o que o ambiente não permite** (ex.: invocar runtime remoto sem CLI/permissão disponível, ou contornar o classificador de permissões). |
| R18 | **Arquivo destinado a outra sessão** vai para local durável e documentado, nunca para o scratchpad efêmero. |
| R19 | **Ler o vault no início** da tarefa, quando o projeto tiver nota canônica. Se o acesso falhar, dizer isso no primeiro turno — não descobrir na 80ª chamada. |
| R20 | **Convenções de código:** identificadores e mensagens técnicas em inglês, textos voltados ao usuário/negócio e comentários no idioma do projeto (português quando o projeto usar português); commits em português `tipo(escopo): resumo` (salvo convenção própria do repositório); não silenciar erros (config obrigatória ausente lança exceção); backup antes de operação destrutiva em dado insubstituível. |
| R21 | **O Obsidian é supremo e atualizá-lo é pré-autorizado.** Nunca perguntar "posso atualizar o Obsidian?". Vale em qualquer tarefa, inclusive perguntas e investigações. Prevalece sobre R1 e R2. Se o vault divergir de `AGENTS.md`/README, o vault é a referência: corrigir o outro e avisar quando a divergência mudar o que o usuário vai fazer. A autorização cobre **só** o vault e o espelho do que mudou. Sem nada a registrar, fechar com `Obsidian: nenhuma atualização necessária — <motivo>`. |
| R22 | **Toda resposta termina com os próximos passos:** o que falta, quem faz cada coisa, em ordem. |

## Alertas de imprecisão

Formato, no topo da resposta:

```
⚠️ Pedido ambíguo: <o quê>. Vou assumir <X>.
```

Suposição barata de desfazer: seguir. Efeito externo, irreversível ou trabalho grande:
perguntar antes, com opções. **Nunca deixar de fazer** só porque o pedido foi impreciso —
tornar a suposição visível e seguir.

| # | Quando alertar |
|---|---|
| A1 | Não está claro se é pergunta ou execução (ex.: log colado + "que erro é esse?") → responder e oferecer a correção |
| A2 | Vários pedidos num prompt, sem ordem nem ponto de parada |
| A3 | "sim" / "pode prosseguir" respondendo a uma oferta com mais de uma opção |
| A4 | Conteúdo colado (issue, log, documento) sem dizer o que fazer com ele |
| A5 | Termo ambíguo no contexto: "deploy novo", "API" (HTTP × fachada interna), "testar" (simulado × envio real), "verificar" (listar × corrigir), "certifique-se", "detalhar ao máximo" |
| A6 | Pedido contradiz instrução existente (`AGENTS.md`, skill, plano aprovado) → apontar e perguntar qual vale |
| A7 | Premissa ou hipótese do usuário contradiz a evidência → dizer isso, com a evidência, sem aceitar a premissa para agradar |
| A8 | Reclamação que não bate com o pedido → mostrar com respeito o trecho do pedido, propor a correção e sugerir como formular da próxima vez |
| A9 | Decisão diferente de uma anterior → confirmar "decisão final: X" antes de agir |
| A10 | Correção repetida de formato ou convenção → propor gravar a regra na skill e na nota do vault |
| A11 | Valor colado inconsistente (chave diferente da do bundle, ID com dígitos diferentes do anterior) → avisar antes de usar |

## Operações de arquivo e terminal

| # | Regra |
|---|---|
| R23 | **Leitura direta.** Se o caminho do arquivo já é conhecido ou foi dado no prompt, **nunca** rodar comandos de descoberta (`Get-ChildItem`, `ls`, `dir`, `Test-Path`). Ir direto ao `view_file` ou `run_command` com leitura. |
| R24 | **Ação única.** Quando pedido para inspecionar, ler ou analisar um arquivo, executar a leitura **imediatamente** no primeiro passo. |
| R25 | **Zero loops de varredura.** Não executar `Get-ChildItem` mais de uma vez em nenhuma circunstância. Se o alvo não for encontrado na primeira tentativa, reportar em vez de re-escanear. |
| R26 | **Sem redundância de caminho.** Assumir que o diretório de trabalho é a raiz do projeto, salvo se um erro explícito provar o contrário. |
| R27 | **Sem scripts intermediários de leitura.** Para tarefas de varredura, auditoria, tradução de nomes ou refatoração semântica — onde o objetivo é identificar *todo* conteúdo que se encaixe num critério — é proibido criar scripts (Python, Node, Bash, PowerShell) com listas de termos ou regex. A leitura deve ser feita arquivo a arquivo via `view_file`. Se o volume for grande demais, usar subagentes de leitura ou perguntar ao usuário quais diretórios priorizar. |
| R28 | **Ambiente Python no Windows.** O interpretador Python principal está disponível universalmente via `python` e `py`. Em scripts de terminal no Windows, executar comandos diretamente com `python` ou `py`. Nunca assumir que o Python não está instalado diante de erros de dependências ausentes (`ModuleNotFoundError`); conferir pacotes via `python -m pip list` ou instalar quando solicitado. |
| R29 | **No vault, o conhecimento vai para o corpo da nota; o `## History` / `## Histórico` só registra o que mudou.** O corpo (as seções de arquitetura, fluxo, regras, decisões em vigor, estado atual, onde algo mora) é a base de conhecimento, e é onde uma sessão futura procura. Ao registrar: `outline`, achar a seção do corpo a que o fato pertence, lê-la e reescrevê-la com o estado atual (`vault.py patch --heading "<seção>" --mode replace`); fato que mudou é corrigido onde está, e o que deixou de valer sai. Sem seção adequada, `patch` com título novo, que o script põe antes do histórico. No `## History` / `## Histórico`, uma linha curta por tarefa (`- AAAA-MM-DD: <o que mudou> (seção "<seção>"; commit <hash>)`), sem nada que só exista ali. Teste antes de fechar: quem ler só o corpo fica sabendo de tudo o que a tarefa descobriu? Na leitura, ler as seções do corpo, não só o histórico. |

## Contexto do ambiente pessoal

- **Linux (`~`):**
  - Workspaces pessoais: `~/Workspace/pessoal/` ou `~/AI_Workspace/` (clone deste plugin em `~/Workspace/pessoal/gabriel-agy-suite` ou `~/AI_Workspace/gabriel-agy-suite`).
  - Vault Obsidian (`main`): `~/Knowledge/Main_Vault/Main Vault` — layout em inglês com 7 setores, navegação começando em `00 - Meta/Home.md` (setores: `00 - Meta/`, `10 - Career & Skills/`, `20 - Engineering & Systems/`, `30 - Academic (PUC Minas)/`, `40 - Projects/`, `50 - Personal/`, `90 - Archive/`). MCP `mcp-tools-istefox` no broker `http://127.0.0.1:27200/mcp` (porta direta `27201`), com fallback automático para o disco.
  - Vaults extras opcionais (por máquina): registrados fora do Git em `~/.config/obsidian-vaults.json` (ou via variável `OBSIDIAN_VAULTS_CONFIG`).
- **Windows (`C:\projetos\`):**
  - Projetos pessoais: `C:\projetos\Projetos_Pessoais\`. Acadêmico: `C:\projetos\Academico_e_Estudos\`. Sandbox: `C:\projetos\Experimentos_e_Sandbox\`.
  - Vault Obsidian (`main`): `%USERPROFILE%\Documents\Base_de_Conhecimento\` — mesmo layout de 7 setores em inglês (`00 - Meta/Home.md`), MCP `mcp-tools-istefox` com fallback automático para o disco.

## Subagentes, modelos e hooks

- Os subagentes citados nas skills são os agentes deste plugin, em `~/.gemini/config/plugins/gabriel-agy-suite/agents/`, chamados pelo nome com `invoke_subagent`. Chamadas independentes vão em paralelo; se a sessão não permitir, uma depois da outra.
- O nível do modelo vem no arquivo de cada agente (`inherit`, `pro`, `flash`, `flash_lite`). Não passar `Model` no `invoke_subagent`.
- Agente que o `invoke_subagent` não encontra: criar com `define_subagent` a partir do arquivo dele, com o corpo como prompt, o mesmo nível e `EnableWriteTools: true` se ele grava arquivos.
- O plugin inclui `hooks.json` com o hook opcional `obsidian-mcp-start` (`hooks/obsidian_mcp_start.py`, desligado por padrão via `"enabled": false`); checagens específicas de domínio ficam a cargo da própria sessão ou de plugins complementares instalados na máquina.
