---
name: doctor
description: Diagnostica a infraestrutura de agentes do usuário no Antigravity — plugins instalados (Core e complementares, igualdade com o clone, validação estrita), agentes com nível e ferramentas do registro, colisões entre plugins, servidor MCP do Obsidian, links do vault, extensões de diagnóstico de plugins instalados e segredos em arquivos de configuração. Só lê, não corrige. Use quando o usuário pedir "roda o doctor", "está tudo configurado?", "por que o MCP/skill/agente não funcionou?", depois de mover pastas ou trocar de máquina, e periodicamente.
---

# Diagnóstico da infraestrutura de agentes

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes.

Esta checagem detecta quebras silenciosas na infraestrutura local do Antigravity (plugin desatualizado em relação ao clone, link simbólico ignorado pelo `agy`, agente com ferramenta fora do registro, colisão de nomes entre plugins instalados lado a lado, MCP/vault inacessível ou credenciais expostas).

## Rodar

```bash
python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/doctor/scripts/doctor.py [--json]
```

Leva cerca de 10 segundos (a varredura de links do vault é a parte lenta). Código de saída 1 se houver ❌.

## O que verifica

| Área | Checagem |
|---|---|
| plugin | `gabriel-agy-suite` e quaisquer plugins complementares em `~/.gemini/config/plugins/` instalados (sem symlink), ligados (`agy plugin list` — plugins desligados de propósito pelo `agy-skillpack` viram `ℹ️`), idênticos ao clone local quando encontrado (`~/Workspace/pessoal/`, `~/AI_Workspace/`, etc.), sem plugins monolíticos antigos ativos e passando em `agy plugin validate --strict` |
| skillpack | lê `~/.gemini/skillpack.json` (ausente = `mine`; corrompido = ❌), reporta o pack ativo e verifica se o `tlc-agy-pack` instalado bate com o `tlc_commit` registrado no estado |
| hooks | para todo plugin com `hooks.json`, valida o JSON e confere se todos os scripts `./hooks/...` citados existem |
| mcp | token do MCP do Obsidian configurado em `~/.gemini/config/mcp_config.json` ou no plugin `mcp-tools-istefox` do vault, e se o servidor responde (`vault.py status`) |
| vault | links quebrados e notas órfãs no vault ativo (via `vault.py links`) |
| skills | frontmatter válido (`name` igual à pasta), duplicatas internas e colisões de nome entre plugins (erro ❌ quando envolve plugin do usuário; só entre plugins de terceiros, ℹ️), sobreposições com `~/.agents/skills` (apenas informativo ℹ️), `shared/regras.md` presente e existência de todos os caminhos de plugin citados |
| agentes | `model` é nível (`pro`, `flash`, `flash_lite`, `inherit`); `tools` só com nomes aceitos pelo registro; `send_message` presente; `subagent: true`; sem colisões entre plugins |
| extensões | executa automaticamente `shared/doctor_ext.py --json` dos plugins do usuário instalados (código de plugin de terceiros não é executado) |
| segredos | permissão de `~/.secrets` e `mcp_config.json`, credenciais soltas em `~/Downloads`, segredos em texto puro em `~/.gemini/config/config.json` (só a regra, nunca o valor) |
| terceiros | resumo numa linha ℹ️ dos problemas achados nos plugins de terceiros (detalhes em `--json`) |

**Plugins do usuário × de terceiros.** São do usuário o `gabriel-agy-suite`, o `agy-skillpack`, os monolíticos antigos (`agent-skills`, `antigravity-skills`) e todo plugin cujo `plugin.json` tem o mesmo dono de repositório GitHub ou o mesmo autor do Core. Os demais (ex.: `tlc-agy-pack` e plugins oficiais do Google) passam pelas mesmas checagens, mas o usuário não os edita: seus ❌/⚠️ viram a linha `ℹ️ [terceiros]` e nunca mudam o código de saída.

**Integração com `agy-skillpack`.** Quando `~/.gemini/skillpack.json` registra plugins desligados pelo pack atual (por exemplo `gabriel-agy-suite` e complementares em modo `tlc`, ou `tlc-agy-pack` em modo `mine`), o `doctor.py` reporta esses desligamentos como `ℹ️` (não `⚠️` nem `❌`) e continua funcionando mesmo com o Core desligado porque plugins desabilitados mantêm seus arquivos em disco. Em uma máquina limpa, o código de saída é `0` em qualquer pack (`mine`, `tlc` ou `both`).

O `agy plugin validate` não confere o campo `tools` dos agentes: nome fora do registro só falha quando o agente é chamado (`tool ... not found in registry`). Por isso a lista de nomes aceitos fica em `AGENT_TOOLS` no `doctor.py`.

## Como responder

1. Rodar e mostrar o resumo (`N quebrado(s), M atenção, K ok`).
2. Para cada ❌ e ⚠️ **novo**: o que significa em uma frase e a correção sugerida pelo script.
3. **Não corrigir sozinho.** A skill diagnostica; corrigir `mcp_config.json`, reinstalar plugin ou ajustar arquivos é ação separada, que precisa de pedido (R2, R4).
4. Se o problema afetar o acesso ao vault, dizer isso logo no começo (R19).

## Fechamento

Registrar no vault (R21), na nota `20 - Engineering & Systems/Antigravity Agent Infrastructure.md`, apenas quebras novas e o que foi feito com elas. Sem novidades, fechar com `Obsidian: nenhuma atualização necessária — diagnóstico sem quebras novas`.
