---
name: varrer-segredos
description: Varre um repositório (árvore de trabalho e, opcionalmente, histórico git) atrás de segredos e dados pessoais — chaves de API, tokens, webhooks, chaves privadas, arquivos .env/credenciais, CPF real, telefone, dumps de dados — sem nunca imprimir o valor. Use antes de push, de tornar um repositório público, de publicar documentação, e quando o usuário pedir "vasculhe por dados sensíveis", "tem segredo no código?", "posso subir pro github?", "verifica se vazou algo".
---

# Varrer segredos e dados pessoais

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes. A regra R7 manda aqui: **nenhum valor
de segredo aparece na resposta, nem parcial**. O script já mascara (mostra só o prefixo público
do formato, como `sk_live_`, e o tamanho); ao inspecionar um achado à mão, manter o mesmo
cuidado.

Antes de publicar um repositório ou subir mudanças com risco de exposição de credenciais ou PII,
a varredura é obrigatória.

## Rodar

```bash
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/varrer-segredos/scripts/scan.py [caminho]                 # árvore de trabalho (o que um `git add -A` levaria)
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/varrer-segredos/scripts/scan.py [caminho] --historico     # + linhas adicionadas nos últimos 300 commits, todas as branches
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/varrer-segredos/scripts/scan.py [caminho] --historico 1000
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/varrer-segredos/scripts/scan.py [caminho] --todos         # inclui arquivos ignorados pelo .gitignore (ex.: conferir .env local)
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/varrer-segredos/scripts/scan.py [caminho] --json
```

Em repositório git, varre os arquivos rastreados **e** os não rastreados que não estão no
`.gitignore`. Fora de git, varre a pasta inteira. Código de saída **1 se houver ERRO**.

## O que ela detecta

| Nível | Regras |
|---|---|
| **ERRO** (formato inequívoco) | chave privada PEM; secret do Clerk/Stripe (`sk_live_`/`sk_test_`); OpenAI; API key e client secret OAuth do Google; AWS; GitHub; Slack; SendGrid; webhook do Discord; `api_token` em URL; **CPF com dígito verificador válido**; arquivo sensível (`.env`, `.pem`, `credentials.json`, `client_secret*.json`, service account, chave SSH, `cached_header*.txt`) rastreado ou prestes a entrar num `git add -A` |
| **AVISO** (heurística) | JWT literal; `Bearer` literal; valor literal atribuído a nome de segredo; variável de segredo preenchida em arquivo de config (`.env`, `.sh`, `.ini`…); telefone em campo de contato; arquivo de dados (`.csv`, `.jsonl`, `.sql`…) acima de 512 KB |
| `HISTORICO_*` | as mesmas regras, nas linhas adicionadas em commits — o segredo pode ter saído do arquivo e continuar no histórico |

Para reduzir falso positivo, as regras de AVISO ignoram: arquivos de teste (`test/`,
`*.test.js`), valores que se descrevem (`access-token`, `test-secret`, `sua-senha`), frases de
placeholder (3+ palavras), `process.env`, `<...>`, `${...}`, e os CPFs de exemplo conhecidos
(`123.456.789-09`, `111.444.777-35`). As regras de ERRO **valem mesmo em arquivo de teste**: uma
chave real num teste continua vazada.

Aceitar um achado de propósito: comentário `varrer-segredos: ignorar` na mesma linha. **Não**
adicionar esse comentário por conta própria — silenciar é decisão do usuário.

## Interpretar e agir

1. **ERRO na árvore de trabalho:** não fazer commit nem push. Mostrar `arquivo:linha` e a regra,
   nunca o valor. Propor a correção: mover o valor para `.env` ou gerenciador de segredos, pôr o
   arquivo no `.gitignore`, trocar dado real por fictício.
2. **ERRO no histórico (`HISTORICO_*`):** apagar do arquivo **não basta** — o valor continua em
   qualquer clone. A correção certa é **rotacionar a credencial** (só o usuário ou quem tem
   acesso pode). Reescrever o histórico (`git filter-repo`) é destrutivo e afeta todos os
   clones: só com pedido explícito, e nunca em repositório compartilhado sem combinar com os
   outros donos (R16).
3. **AVISO:** inspecionar a linha. Para julgar sem expor, olhar a **forma** do valor (tamanho,
   tipos de caractere, se é frase ou aleatório), não o valor. Dizer ao usuário o veredito com a
   justificativa: "parece placeholder porque é uma frase de 4 palavras".
4. Se estiver limpo e o usuário pediu para subir: oferecer o push, **não fazer sozinho** (R4).

## Fechamento

Uma linha com o resultado (`N erro(s), M aviso(s)`), os achados com `arquivo:linha` e
veredito, e o que fazer em cada um. Registrar no vault (R21) só o que for achado real e o que
foi decidido (sem o valor).
