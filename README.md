# gabriel-agy-suite

Core Antigravity plugin with general software engineering, personal productivity, academic, and Obsidian knowledge-base skills, subagents, and global rules.

This repository is the canonical source of the plugin: skills, subagents, rules, and shared helpers are edited here and installed into `~/.gemini/config/plugins/gabriel-agy-suite`.

| Folder | Contents |
|---|---|
| `rules/AGENTS.md` | Always-on plugin rule (language convention `R0`, Wayland `wl-copy` note) |
| `hooks.json` & `hooks/` | Optional lifecycle hooks (`obsidian-mcp-start` → `hooks/obsidian_mcp_start.py`, shipped with `"enabled": false` by default) |
| `shared/regras.md` | Universal rules (`R0–R29`) and ambiguity alerts (`A1–A11`) referenced by all skills and subagents |
| `skills/<name>/` | Global skills (`SKILL.md` and optional `scripts/`) |
| `agents/<name>.md` | Subagents invoked by skills via `invoke_subagent` |
| `tools/agy-skillpack/` | Antigravity skill-pack switcher (`skillpack.py`, `tlc.txt`, `SKILL.md.tmpl`) |
| `tests/` | Automated unit and integration tests (`python3 -m unittest discover -s tests`) |

## Edit and Install

After changing any skill, subagent, rule, or script in this clone:

```bash
agy plugin validate . --strict
agy plugin install .
python3 skills/doctor/scripts/doctor.py
git add <changed-files>
git commit -m "<tipo>: <resumo>"
```

`agy plugin install .` copies the plugin into `~/.gemini/config/plugins/gabriel-agy-suite` (a real copy is required because Antigravity ignores symlinked plugins). Never edit or commit inside the installed copy; always edit this clone and reinstall. `doctor.py` warns whenever the installed copy diverges from the clone.

## Install on Another Machine

```bash
# Personal workspace (either ~/Workspace/pessoal or ~/AI_Workspace works automatically with doctor.py)
git clone https://github.com/gabrielsnamaro/gabriel-agy-suite ~/Workspace/pessoal/gabriel-agy-suite
agy plugin install ~/Workspace/pessoal/gabriel-agy-suite
```

## Optional Multi-Vault Configuration (`vault.py`)

`skills/obsidian/scripts/vault.py` defaults to your personal `main` vault (`~/Knowledge/Main_Vault/Main Vault` or `~/Documents/Base_de_Conhecimento`, falling back to Obsidian's `obsidian.json`).

To register extra vaults on a specific machine (for example, a separate work vault) without modifying this repository, create `~/.config/obsidian-vaults.json` (or point `OBSIDIAN_VAULTS_CONFIG` to a custom JSON file):

```json
{
  "default": "main",
  "vaults": {
    "work": {
      "paths": ["~/Knowledge/Work_Vault"],
      "cwd_markers": ["work-projects", "client-repo"]
    }
  }
}
```

When present, `vault.py --vault <name>`, `vault.py use <name> --sync-mcp`, `vault.py toggle --sync-mcp`, and `auto` directory-based routing automatically discover all registered vaults. On machines without a personal `main` vault, set `"default": "<vault-name>"` so `auto` resolves directly to that vault everywhere (without a config file, `auto` falls back to Obsidian's `obsidian.json`, while an explicit `--vault main` points to the non-existent default `main` path).

## Optional Obsidian MCP Auto-Start Hook (`hooks/obsidian_mcp_start.py`)

This plugin ships `hooks/obsidian_mcp_start.py` and registers `obsidian-mcp-start` in `hooks.json` with `"enabled": false` by default. When enabled, it launches Obsidian (in headless `xvfb-run` mode on Linux when available) whenever the local MCP Connector port (`127.0.0.1:27200`) is down. On Linux, `python3 hooks/obsidian_mcp_start.py --open-visible %U` stops any hidden instance and opens Obsidian with a normal window.

## Skill-Pack Switcher (`agy-skillpack`)

`tools/agy-skillpack/skillpack.py` switches Antigravity between your plugins (`mine`), the Tech Leads Club (TLC) skill pack (`tlc`), or both (`both`). Because Antigravity ignores symlinked plugins and toggles customizations per plugin, the tool generates two real plugins under `~/.cache/agy-skillpack/` and installs them with `agy plugin install`:

- `tlc-agy-pack`: third-party plugin built from a local clone of [tech-leads-club/agent-skills](https://github.com/tech-leads-club/agent-skills) and `tools/agy-skillpack/tlc.txt` (includes TLC's `LICENSE`; version `0.1.0+<commit>`).
- `agy-skillpack`: own plugin (same author and repository as Core, always enabled) exposing only `/skillpack` so you can switch back from inside Antigravity even in `tlc` mode.

| Pack | Your plugins (Core + companions) | `tlc-agy-pack` | `agy-skillpack` |
|---|---|---|---|
| `mine` | enabled | disabled | enabled |
| `tlc` | disabled | enabled | enabled |
| `both` | enabled | enabled | enabled |

Your plugins are discovered by reusing `skills/doctor/scripts/doctor.py`'s ownership logic (`_plugin_identity` / `_own_plugins`). Third-party plugins (other than `tlc-agy-pack`) and standalone skills in `~/.agents/skills/` are never modified; `status` reports standalone skills in `~/.agents/skills/` as info because Antigravity loads them in every pack.

### Setup and Usage

```bash
# 1. Clone the Tech Leads Club skills repo (~/Workspace/pessoal/tlc-agent-skills or ~/AI_Workspace/tlc-agent-skills is auto-detected)
git clone https://github.com/tech-leads-club/agent-skills ~/Workspace/pessoal/tlc-agent-skills

# 2. Expose the CLI without touching ~/.local/bin/skillpack
ln -sf ~/Workspace/pessoal/gabriel-agy-suite/tools/agy-skillpack/skillpack.py ~/.local/bin/agy-skillpack

# 3. Inspect or switch packs (shorthand: `agy-skillpack tlc`)
agy-skillpack status
agy-skillpack use tlc [--dry-run]
agy-skillpack use both [--dry-run]
agy-skillpack use mine [--dry-run]
agy-skillpack list [mine|tlc|both]
agy-skillpack update tlc [--apply]
```

Pass `--tlc-clone <path>` (or set `AGY_SKILLPACK_TLC_CLONE`) if the TLC clone lives in a non-standard directory. State is stored in `~/.gemini/skillpack.json` (missing = `mine`, corrupt = exit 2); switching back to `mine` or `both` re-enables only the plugins `agy-skillpack` itself disabled. In open Antigravity sessions, skills, subagents, and rules switch on the next turn (run `/skills reload` in the CLI TUI if slash autocomplete needs refreshing); restart sessions so lifecycle hooks match too.

Run the test suite with:

```bash
python3 -m unittest discover -s tests -v
```

## Companion Add-On Plugins

Additional domain- or team-specific plugins can be installed side-by-side under `~/.gemini/config/plugins/<other-plugin>/`. Antigravity merges `rules/AGENTS.md`, `skills/`, and `agents/` across enabled plugins.

When running `skills/doctor/scripts/doctor.py`, Core automatically:
- validates all installed plugins under `~/.gemini/config/plugins/` and their `hooks.json` files;
- reads `~/.gemini/skillpack.json`, treating plugins intentionally disabled by the active pack as `ℹ️` instead of `⚠️`/`❌`, and verifying that installed `tlc-agy-pack` matches the `tlc_commit` recorded in state;
- checks for cross-plugin skill or subagent name collisions (reported as `❌` errors when one of your plugins is involved), while standalone overlaps in `~/.agents/skills/` are reported as `ℹ️` info only;
- executes any optional `shared/doctor_ext.py --json` check script shipped by your companion plugins.

Your plugins are Core, the legacy monolithic plugins, and any plugin whose `plugin.json` has the same GitHub repository owner or author as Core. Third-party plugins (for example, the official Google plugins) are still checked, but their problems are summarized in one `ℹ️ [terceiros]` line (details in `--json`) and never change the exit code; collisions only among third-party plugins are `ℹ️` too.

## Conventions

- **Skill frontmatter:** only `name` (matching folder name) and `description`.
- **Internal paths:** always reference the installed plugin path (`~/.gemini/config/plugins/gabriel-agy-suite/...`) so commands work from any working directory.
- **Project documentation:** skills and subagents read and maintain each repository's `AGENTS.md` and `README.md`.
- **Subagents:** invoked by name via `invoke_subagent` (parallel calls when independent), without passing `Model`. Missing agents can be registered via `define_subagent` from `agents/<name>.md`.
- **Subagent frontmatter:** `name`, `description`, `model` (`pro`, `flash`, `flash_lite`, or `inherit`), `tools`, `mainAgent: false`, `subagent: true`, and prompt starting with `# <name>`.

## Subagent Model Tiers and Tools

`model` accepts tier names only (`inherit`, `pro`, `flash`, `flash_lite`). Core workflow subagents (`implementador`, `verificador`, `revisor-segredos`, `sincronizador-docs`, `sincronizador-vault`, `rastreador-log`, `classificador-pastas`, `executor-pastas`) run on `flash` to keep orchestration fast and cost-bounded while the main session handles planning and integration.

Allowed subagent tools validated by `doctor.py` (`AGENT_TOOLS`): `view_file`, `write_file`, `edit_file`, `run_command`, `manage_task`, `read_url_content`, `search_web`, `send_message` (required in every subagent), plus standard IDE read/write tool names. `agy plugin validate` does not validate tool names, so run `doctor.py` after editing subagent frontmatter.
