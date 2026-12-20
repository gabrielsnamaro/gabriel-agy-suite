---
name: deploy
description: Checklist de publicação por alvo (Vercel, Cloud Run, plataformas web/Node/container e projetos gerenciados), com as checagens antes e a verificação depois. Use quando o usuário pedir "faça o deploy", "sobe pra produção", "publica", "precisa de redeploy?", "vercel --prod", ou quando uma alteração terminada precisar chegar ao ambiente em que roda.
---

# Deploy por alvo

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes. Pular etapa de checagem
antes de publicar é a causa mais comum de incidente em produção.

**Regra que atravessa todos os alvos:** antes de qualquer comando que publique, confirmar em uma
linha o **alvo exato** (projeto, branch, domínio, ambiente) quando a instrução for ambígua ou
tiver mudado durante a conversa (R16, alerta A9).

## Checklist universal (pré-deploy)

| Etapa | Verificação |
|---|---|
| 1. Alvo e branch | confirmar projeto, conta/organização, branch e ambiente (`production` vs `preview`/`staging`) |
| 2. Configuração | conferir variáveis obrigatórias com `levantar-config` (nomes completos, sem `*`, sem valores — R7, R8) |
| 3. Build e testes | rodar testes unitários e build local (`npm test`, `npm run build`, `pytest`, etc.) |
| 4. Working tree limpo | conferir `git status --short`: nenhum log temporário de debug nem alteração fora de commit (R11) |
| 5. Segredos | se houver mudança sensível, rodar `varrer-segredos` antes de subir |

## Vercel / Frontends & APIs Node

| Etapa | Comando / verificação |
|---|---|
| 1. Config | `python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/levantar-config/scripts/config.py <repo> --vercel` (evitar colar `vercel env ls` cru no chat — R7) |
| 2. Build | `npm test` e `npm run build` localmente |
| 3. Publicar | `npx --no-install vercel --prod` (com pedido explícito) |
| 4. Verificar | abrir a URL publicada e checar um fluxo real; `npx --no-install vercel logs <deployment>` se falhar |

Env nova só passa a valer depois de novo deploy — responder isso quando o usuário perguntar
"é preciso fazer o redeploy?".

## Cloud Run / Containers / Plataformas PaaS

| Etapa | Comando / verificação |
|---|---|
| 1. Conta e projeto | `gcloud config list` (ou equivalente da plataforma) para confirmar conta e projeto ativo |
| 2. Publicar | preferir o script ou workflow documentado no próprio repositório em vez de montar flags à mão |
| 3. Verificar | checar status da revisão/serviço (`gcloud run services describe`, healthcheck HTTP, logs recentes) |

## Sempre

- **Perguntar antes de publicar** (R4), salvo exceção documentada por plugin complementar ou pelo próprio repositório.
- Nunca imprimir valor de env ou secret (R7); comandos saem com `$VARIAVEL` ou deixando o valor para entrada interativa.
- Se o usuário disser que apagou um deploy para refazer, **não** tentar restaurar o antigo.
- Depois de publicar, registrar no vault (R21, R29): o que está publicado, onde e desde quando, na seção do corpo da nota canônica que descreve produção/publicação, e uma linha curta no histórico.
