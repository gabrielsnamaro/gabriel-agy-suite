---
name: roteiro-estudo
description: Monta roteiro de estudo como checklist de tópicos a partir de PDF, ementa ou material de aula, SEM escrever as definições. Use quando o usuário pedir "faça um roteiro de estudo", "liste os tópicos dessa matéria", "o que preciso estudar desse PDF", em contexto acadêmico.
---

# Roteiro de estudo: tópicos, não conteúdo

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes.

**A regra central, dita pelo usuário:** "não é uma base de conhecimento, é para separar
tópicos, não é pra definir as coisas!".

O roteiro serve para ele **saber o que estudar**, não para substituir o estudo. Escrever as
definições tira o valor do material.

## O que fazer

- Extrair a estrutura do material: unidades, capítulos, seções, subtópicos.
- Produzir checklist hierárquico, com caixas `- [ ]`.
- Cada item é o **nome do tópico**, no máximo com uma frase dizendo o recorte quando o título
  for ambíguo.
- Marcar o que o material trata em profundidade e o que só menciona, se isso for visível.
- Indicar a origem (capítulo, página, slide) para ele voltar à fonte.

## O que não fazer

- Não escrever definição, explicação, exemplo resolvido ou resumo do conteúdo.
- Não acrescentar tópico que não está no material, salvo numa seção separada e marcada como
  sugestão.
- Não transformar em material de revisão: isso é outro pedido, e vale perguntar se é o que
  ele quer.

## Formato

```markdown
# Roteiro — <matéria>

Fonte: <arquivo / capítulos>

## <Unidade>
- [ ] <tópico>
  - [ ] <subtópico>
```

Salvar no diretório atual, com o nome que ele indicar. Se já existir arquivo de roteiro
daquela matéria, atualizar em vez de criar outro.

## Vault

No Main Vault, o conteúdo acadêmico fica no setor `30 - Academic (PUC Minas)/` (nota índice `30 - Academic (PUC Minas)/Study Topics Index.md`). Normalmente o roteiro de estudo fica só no diretório do curso; registrar no vault só se o usuário pedir.
