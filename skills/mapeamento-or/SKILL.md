---
name: mapeamento-or
description: Resolve exercício de mapeamento objeto-relacional entregando SOMENTE o que o enunciado pede (em geral só o esquema relacional), sem DDL, diagrama ou explicação extra não solicitada. Use quando o usuário pedir "faça o mapeamento objeto-relacional", "converta esse diagrama de classes para o modelo relacional", "qual o esquema relacional disso", em contexto acadêmico.
---

# Mapeamento objeto-relacional

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes.

**Regra central:** entregar **somente o que o exercício pede** (R2). O usuário já disse que o
exercício deve conter "SOMENTE o esquema relacional" e não o que o enunciado não pediu. Se ele
pede o esquema, não entregar também o DDL, nem o diagrama, nem a justificativa — a não ser que
o enunciado peça.

## 1. Antes de resolver

Listar o que o enunciado pede, literalmente. Se pedir mais de uma coisa, numerar. Se algum
item for ambíguo, aplicar o alerta A5: dizer como vai interpretar e seguir.

## 2. Regras de mapeamento

| Construção OO | Mapeamento |
|---|---|
| Classe | relação (tabela), com chave primária |
| Atributo simples | atributo da relação |
| Atributo multivalorado | relação própria, com chave estrangeira para a origem |
| Atributo composto | decompor nos componentes |
| Associação 1:1 | chave estrangeira no lado de participação obrigatória |
| Associação 1:N | chave estrangeira no lado N |
| Associação N:N | relação própria, com as duas chaves estrangeiras compondo a chave primária |
| Classe associativa | relação própria, com os atributos da associação |
| Agregação / composição | como associação; composição costuma justificar chave composta e exclusão em cascata |
| Herança | conforme o que o enunciado pedir: tabela única com discriminador, tabela por subclasse, ou tabela por classe concreta. Se o enunciado não disser, declarar a estratégia escolhida em uma linha |

## 3. Formato da resposta

Notação usual, uma relação por linha, chave primária sublinhada ou marcada, chave estrangeira
indicada:

```
Cliente(_id_, nome, email)
Pedido(_id_, data, cliente_id→Cliente)
```

Entregar em bloco de código, para copiar. Se o enunciado pedir PDF, gerar no **diretório
atual**.

## 4. Não fazer

- Não acrescentar DDL, índice, tipo de dado, constraint ou normalização que o enunciado não
  pediu.
- Não "melhorar" o modelo do enunciado: mapear o que está lá, mesmo que o modelo pareça
  imperfeito. Se houver erro no enunciado, apontar numa linha separada, depois da resposta.
- Não entregar explicação longa do raciocínio, salvo se o exercício pedir justificativa.
