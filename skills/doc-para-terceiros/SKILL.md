---
name: doc-para-terceiros
description: Escreve material cujo leitor não é o usuário — guia de teste para QA, documentação de API para colegas, resposta de issue, instruções de uso. Use quando ele pedir "faça um guia para a QA", "documente a API", "escreva a resposta dessa issue", "explique para o time", ou qualquer entrega que outra pessoa vai ler.
---

# Documento para outra pessoa ler

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes. O que muda aqui é o **leitor**: não
é o usuário, é quem vai receber o material. Linguagem, profundidade e formato se ajustam a
essa pessoa, não ao gosto do usuário.

## 1. Identificar o leitor

Antes de escrever, declarar numa linha para quem é ("Escrito para: QA iniciante, sem contexto
do projeto"). Se o pedido não disser, inferir e **declarar a suposição** (alerta A1/A5) em vez
de perguntar e travar.

| Leitor | O que ele precisa |
|---|---|
| QA iniciante | passo a passo literal, o que é esperado em cada passo, como reportar falha. Nada de jargão do código |
| Colega desenvolvedor | contrato, exemplos de chamada, erros possíveis, limites |
| Gestão / não técnico | o que mudou para o negócio, risco, o que precisa de decisão |
| Autor da issue | resposta direta, o que foi feito ou por que não será feito |

## 2. Regras de conteúdo

- **Nunca incluir segredo** (R7): token, chave, senha, URL assinada. Exemplos usam valores
  fictícios.
- **Nunca incluir dado real de cliente**: CPF, telefone, e-mail, nome. Já houve CPF real em
  commit; em documento que circula o risco é maior.
- **Sem sigla sem legenda** (R8) e sem abreviação com `*` em nome de env ou arquivo.
- Caminho e comando sempre completos, prontos para copiar.
- Se o documento afirma comportamento do sistema, verificar no código ou no log antes (R9) —
  documento para terceiro propaga erro.

## 3. Formato de entrega

Perguntar não; **entregar as duas formas quando fizer sentido**:

1. **Arquivo local**, no projeto ou em `~/Downloads`, com o caminho dito na resposta. O
   usuário já pediu isso: "nn consegue só me mandar aqui pra download? ou salvar no meu
   computador?".
2. **Artifact publicado** quando for material visual, longo ou que ele vá compartilhar por
   link — e dizendo que é privado por padrão.

Casos específicos:

- **Resposta de issue ou mensagem para colar:** entregar dentro de bloco de código, para
  copiar sem formatação perdida.
- **Documentação de API versionável:** markdown no repositório, em `docs/`, se não houver
  informação sensível. Se houver, dizer o que ficou de fora e por quê.
- **Guia de teste:** organizar por perfil de acesso ou por fluxo, com resultado esperado em
  cada caso e um lugar para a pessoa anotar o que falhou.

## 4. Fechamento

- Dizer numa linha para quem o documento foi escrito, para o usuário poder corrigir o alvo.
- Registrar no vault (R21) que o documento existe, onde está e para quem serve — sem copiar o
  conteúdo inteiro para lá.
