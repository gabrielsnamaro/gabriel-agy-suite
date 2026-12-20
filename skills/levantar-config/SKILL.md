---
name: levantar-config
description: Levanta as variáveis de ambiente e propriedades de configuração que o código de um projeto lê e compara com o que está definido (.env, .env.example, Vercel), sem nunca mostrar valores, e entrega os comandos exatos para cadastrar o que falta. Use quando o usuário perguntar "quais envs faltam?", "quais properties preciso configurar?", "o que preciso cadastrar para implantar?", "liste as envs (sem valores)", ou antes de um deploy.
---

# Levantar configuração (envs e propriedades)

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes. Duas regras mandam aqui:
- **R7:** nenhum valor aparece, nunca. O script só lê os nomes e se a variável está preenchida
  ou vazia.
- **R8:** nomes completos, sem `*` nem abreviação.

## Rodar

```bash
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/levantar-config/scripts/config.py [projeto]            # código × .env × .env.example
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/levantar-config/scripts/config.py [projeto] --vercel   # + `npx --no-install vercel env ls` (só nomes e ambientes)
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/levantar-config/scripts/config.py [projeto] --json
```

O que o script reconhece:
- **Node:** `process.env.X`, `process.env['X']`, `env.X` (objeto `env` recebido por parâmetro) e
  qualquer helper terminado em `Env` (`getEnv`, `getNumberEnv`, `getPositiveIntegerEnv`…).
- **Vite:** `import.meta.env.VITE_X`.
- **Python:** `os.getenv('X')`, `os.environ.get('X')`, `os.environ['X']`.
- **Apps Script / properties:** `_requiredProp`, `_prop`, `_numProp`, `getProperty`, `ENV.X`.
- **Nome dinâmico** em template literal (`` getEnv(`SERVICE_${id}_BASE_URL`) ``): casado contra
  as chaves do `.env`.

**Obrigatoriedade:**

| Leitura | Classificação |
|---|---|
| `_requiredProp` ou `getEnv` sem fallback | obrigatória |
| `_prop` ou `getEnv` com fallback | opcional |
| variável com `||`/`??` depois (tem padrão) ou antes (é alternativa de outra) | opcional |
| demais casos | `?`, conferir no código |

## Como responder

1. Rodar o script. Num projeto com `.vercel/` e deploy em jogo, usar `--vercel`.
2. Entregar em blocos curtos, com o comando exato de cada item (o valor é sempre o usuário quem
   preenche):

| Situação | O que entregar |
|---|---|
| Falta ou está vazia no `.env` | a linha `NOME=` para ele completar |
| Falta na Vercel e é obrigatória | `npx --no-install vercel env add NOME production` (o valor é pedido de forma interativa). Lembrar que **env nova só vale depois de novo deploy** |
| Falta na Vercel com obrigatoriedade `?` | **ler a linha indicada antes de mandar criar**: costuma ser alternativa de outra (`GOOGLE_CREDENTIALS_JSON` × `GOOGLE_APPLICATION_CREDENTIALS`) |
| Propriedade remota não legível via CLI | o caminho no painel de configuração do ambiente e quais chaves são obrigatórias (R17) |
| Lida pelo código mas ausente do `.env.example` | sugerir acrescentar (só o nome) |
| No `.env.example` mas não lida pelo código | "possivelmente obsoleta"; confirmar antes de propor remoção, porque pode haver leitura por um padrão não reconhecido |

3. Nunca criar `.env` com valores, nunca rodar `vercel env add` sem pedido, nunca copiar valor
   de um `.env` para outro (R4, R7).

## Limitações conhecidas

- Projeto cuja configuração é um objeto estático em código (ex.: `env.js`) e não variável de
  ambiente: o script devolve 0 variáveis. Nesse caso, ler o módulo de configuração direto.
- Alternativas em linhas separadas (`if (A) … else if (B)`) não são detectadas: por isso existe
  a categoria `?`.

## Fechamento

Registrar no vault (R21) só os **nomes** de configuração novos ou que mudaram, na nota canônica
do projeto. Nunca valores.
