---
name: uml-drawio
description: Produz diagramas UML em formato .drawio (casos de uso, classes de domínio, sequência) com a notação correta — estereótipos, agregação, composição, cardinalidade, herança de atores, classe associativa. Use quando o usuário pedir "faça o diagrama de casos de uso", "diagrama de classes em drawio", "modele o domínio", em contexto acadêmico.
---

# Diagrama UML em `.drawio`

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes.

**Regra que atravessa tudo:** fazer **somente** o que o enunciado pede (R2). O usuário já
corrigiu diagrama entregue além do pedido. Se o exercício pede casos de uso, não entregar
também diagrama de classes.

## Notação que ele cobra

| Elemento | Como representar |
|---|---|
| Estereótipos | `<<include>>`, `<<extend>>` nos casos de uso; `<<entity>>`, `<<boundary>>` quando o enunciado pedir |
| Herança de atores | seta de generalização entre atores, quando um ator é especialização de outro |
| Agregação | losango **vazado** no lado do todo |
| Composição | losango **preenchido** no lado do todo |
| Associação simples | linha, sem losango |
| Cardinalidade | em **todas** as pontas: `1`, `0..1`, `1..*`, `*` |
| Relação N:N | **classe associativa**, não associação direta muitos-para-muitos |
| Navegabilidade | seta só quando o enunciado tratar disso |

## Procedimento

1. Ler o enunciado inteiro e listar o que ele pede, item por item, antes de desenhar.
2. Extrair atores, casos de uso ou classes do texto do enunciado — sem inventar entidade que
   o enunciado não menciona.
3. Gerar o `.drawio` (XML `mxGraphModel`) com layout legível: elementos sem sobreposição,
   rótulos de cardinalidade perto da ponta certa.
4. Salvar no diretório atual, salvo indicação diferente.
5. Dizer, numa lista curta, qual item do enunciado cada parte do diagrama atende — assim ele
   confere a cobertura sem abrir o arquivo.

## Erros a evitar

- Classe ou caso de uso que o enunciado não pede.
- Cardinalidade faltando em alguma ponta.
- N:N sem classe associativa.
- Confundir agregação com composição: composição implica que a parte não existe sem o todo.
- Arquivo salvo em outro diretório que não o atual.
