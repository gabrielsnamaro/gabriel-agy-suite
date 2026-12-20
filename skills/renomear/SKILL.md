---
name: renomear
description: Renomeia identificadores (funções, variáveis, classes, arquivos) em cadeia, sem deixar alias nem fachada de compatibilidade. Use quando o usuário pedir "renomeie X para Y", "traduza os identificadores para inglês", "padronize os nomes", "sem alias", ou quando um plano aprovado incluir renomeação.
---

# Renomear sem deixar alias

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes. O usuário é explícito sobre isso:
"eu quero que mude nomes, não crie aliases!" e "esse FileLogger é uma gambiarra, mude a
referência nos outros arquivos, não deixe um alias".

## 1. Levantar os nomes

- **Ler os arquivos**, não só fazer grep. O usuário já criticou o caminho oposto: "pq não
  simplesmente leu o arquivo → encontrou palavra em português → traduziu?" (R13).
- A busca textual (`grep_search`, ou `rg` pelo `run_command`) serve para encontrar as **referências** depois que o nome já foi identificado pela
  leitura, não para descobrir o que renomear.

## 2. Tabela antes de mexer

| Antigo | Novo | Arquivos afetados |
|---|---|---|

- Mais de 5 arquivos: gerar plano com a skill `planejar` em vez de aplicar direto.
- Convenção de idioma (R20): identificadores e mensagens técnicas em inglês; textos de
  negócio (e-mail ao cliente, mensagem de UI, nota ao usuário) no idioma do projeto (português quando o projeto usar português). Traduzir identificador não significa traduzir string voltada ao usuário.

## 3. Aplicar

- Mudar **todas** as referências. Nenhum `const nomeAntigo = nomeNovo`, nenhuma função
  encaminhadora, nenhum "mantive por compatibilidade" (R3).
- Transformação mecânica em massa vai por script, não à mão (R6), e o resultado é conferido
  contra o original.
- Alterar só o que o pedido cobre (R2). Renomear não é licença para reorganizar o arquivo.

## 4. Quando o alias teria razão de existir

Existem casos em que remover o nome antigo quebra algo fora do código:

| Caso | Por quê |
|---|---|
| Função chamada por trigger agendado externo | o agendamento guarda o **nome em texto**; renomear quebra em silêncio |
| Handler ou rota registrada externamente | o chamador/roteador externo ainda envia o nome antigo |
| Função chamada de fora (Web App, biblioteca, contrato público) | o chamador não está neste repositório |

Nesses casos, **perguntar** (R3, alerta A7), com a evidência: explicar qual contrato externo
quebra e apresentar opções (atualizar o agendador/chamador, usar migração documentada ou parar).
Nunca decidir sozinho por deixar alias em silêncio.

## 5. Verificar e fechar

- Procurar o nome antigo no repositório; o que sobrar precisa de justificativa explícita.
- Rodar as checagens rápidas do projeto (sintaxe, lint, testes unitários).
- Um commit local em português (R20), sem push (R4). Se os arquivos foram editados via ferramentas da IDE na sessão principal no turno atual, aguardar o "Aceitar alterações" do usuário antes de commitar (D3 / R4).
- Registrar no vault (R21) se a renomeação mudou nome de componente documentado: a nota
  canônica precisa dos nomes novos, senão a próxima sessão procura pelo antigo.
