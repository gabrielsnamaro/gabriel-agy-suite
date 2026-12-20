#!/usr/bin/env python3
"""Diagnóstico da infraestrutura de agentes (Antigravity + plugins instalados + vault) do usuário.
Só lê; não corrige nada. Nunca imprime valor de segredo.

Descobre automaticamente o plugin Core (`gabriel-agy-suite`) e quaisquer plugins complementares
instalados em `~/.gemini/config/plugins/`, valida `hooks.json`, verifica colisões de nomes entre
plugins (erros) e sobreposições com `~/.agents/skills` (informativo), e executa ganchos opcionais
`shared/doctor_ext.py --json` que plugins complementares forneçam.

Plugins do usuário (o Core, os monolíticos antigos e os de mesmo dono de repositório GitHub ou mesmo
autor do Core) passam por todas as checagens. Os de terceiros (ex.: plugins oficiais do Google) são
checados também, mas seus problemas viram uma linha ℹ️ (detalhes no --json) e nunca mudam o código
de saída; colisão de nome que envolve plugin do usuário continua erro.

Uso: doctor.py [--json]
Saída: ✅ ok, ℹ️ info, ⚠️ atenção, ❌ quebrado. Código de saída 1 se houver ❌.
"""
import filecmp
import glob
import json
import os
import re
import shutil
import stat
import subprocess
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

HOME = os.path.expanduser("~")
CORE_PLUGIN_NAME = "gabriel-agy-suite"
SWITCHER_PLUGIN_NAME = "agy-skillpack"
TLC_PLUGIN_NAME = "tlc-agy-pack"
LEGACY_PLUGINS = ("agent-skills", "antigravity-skills")
SKILLPACK_PACKS = ("mine", "tlc", "both")
PLUGINS_DIR = f"{HOME}/.gemini/config/plugins"
SKILLPACK_STATE = f"{HOME}/.gemini/skillpack.json"
STANDALONE_SKILLS_DIR = f"{HOME}/.agents/skills"
INSTALLED = f"{PLUGINS_DIR}/{CORE_PLUGIN_NAME}"
SELF_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
MCP_CONFIG = f"{HOME}/.gemini/config/mcp_config.json"
AGY = shutil.which("agy") or (f"{HOME}/.gemini/bin/agy.exe" if os.name == "nt" else f"{HOME}/.gemini/bin/agy")
VAULT_PY = f"{SELF_ROOT}/skills/obsidian/scripts/vault.py"
SCAN_PY = f"{SELF_ROOT}/skills/varrer-segredos/scripts/scan.py"

# Níveis que o campo `model` dos agentes aceita (`agy plugin validate` recusa nome de modelo).
MODEL_TIERS = {"pro", "flash", "flash_lite", "inherit"}
# Ferramentas que um subagente consegue iniciar. O `agy plugin validate` não confere o campo
# `tools`: nome fora do registro só falha na chamada ("tool ... not found in registry").
AGENT_TOOLS = {
    "read_file", "view_file", "write_file", "edit_file", "run_command", "manage_task",
    "read_url_content", "search_web", "send_message", "grep_search",
    "list_dir", "find_by_name", "write_to_file", "replace_file_content",
    "ask_question", "update_steps", "invoke_subagent", "define_subagent",
    "manage_subagents", "schedule", "run_workflow", "swarm",
}
COMPARE_IGNORED = [".git", "__pycache__"]

results = []


def add(area, status, msg, fix=""):
    results.append({"area": area, "status": status, "msg": msg, "fix": fix})


def run(cmd, stdin=None, cwd=None, timeout=60):
    try:
        p = subprocess.run(
            cmd, input=stdin, capture_output=True, text=True,
            encoding="utf-8", errors="replace", cwd=cwd, timeout=timeout,
        )
        return p.returncode, p.stdout or "", p.stderr or ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 99, "", str(exc)


def load_json(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def frontmatter(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            m = re.match(r"^---\n(.*?)\n---\n", fh.read(), re.S)
        return m.group(1) if m else None
    except OSError:
        return None


def _vault_from_registry():
    """Lê o vault `default` de ~/.config/obsidian-vaults.json (ou OBSIDIAN_VAULTS_CONFIG)."""
    cfg_path = os.path.expanduser(
        os.environ.get("OBSIDIAN_VAULTS_CONFIG", "~/.config/obsidian-vaults.json")
    )
    data = load_json(cfg_path)
    if not isinstance(data, dict):
        return None
    vaults = data.get("vaults")
    if not isinstance(vaults, dict):
        return None
    default_name = str(data.get("default") or "main").strip().lower()
    entry = None
    for k, v in vaults.items():
        if str(k).strip().lower() == default_name:
            entry = v
            break
    if entry is None:
        return None
    raw_paths = []
    if isinstance(entry, str):
        raw_paths = [entry]
    elif isinstance(entry, list):
        raw_paths = [str(p) for p in entry]
    elif isinstance(entry, dict):
        rp = entry.get("paths")
        if isinstance(rp, str):
            raw_paths = [rp]
        elif isinstance(rp, list):
            raw_paths = [str(p) for p in rp]
        elif isinstance(entry.get("path"), str):
            raw_paths = [entry["path"]]
    for raw in raw_paths:
        expanded = os.path.expanduser(raw)
        if os.path.isdir(expanded):
            return expanded
    return None


def _detect_vault():
    """Detecta a raiz do vault Obsidian ativo (alinhado com vault.py)."""
    env_vault = os.environ.get("OBSIDIAN_VAULT")
    if env_vault and os.path.isdir(os.path.expanduser(env_vault)):
        return os.path.expanduser(env_vault)
    from_registry = _vault_from_registry()
    if from_registry:
        return from_registry
    for c in (
        f"{HOME}/Knowledge/Main_Vault/Main Vault",
        f"{HOME}/Documents/Base_de_Conhecimento",
    ):
        if os.path.isdir(c):
            return c
    first_valid = None
    for cfg_path in (
        f"{HOME}/.config/obsidian/obsidian.json",
        f"{HOME}/.var/app/md.obsidian.Obsidian/config/obsidian/obsidian.json",
    ):
        data = load_json(cfg_path)
        vaults = (data.get("vaults") or {}) if isinstance(data, dict) else {}
        for info in vaults.values():
            if not isinstance(info, dict):
                continue
            path = info.get("path")
            if path and os.path.isdir(path):
                if info.get("open"):
                    return path
                if first_valid is None:
                    first_valid = path
    return first_valid or f"{HOME}/Knowledge/Main_Vault/Main Vault"


def _detect_clone(plugin_name):
    """Detecta o clone local de um plugin pelo nome (suporta ~/Workspace/pessoal, ~/AI_Workspace, etc.)."""
    for c in (
        f"{HOME}/Workspace/pessoal/{plugin_name}",
        f"{HOME}/AI_Workspace/{plugin_name}",
        f"{HOME}/dev/pessoal/{plugin_name}",
        f"C:/projetos/Projetos_Pessoais/{plugin_name}",
    ):
        if os.path.isdir(c):
            return c
    return None


def _discover_installed_plugins(plugins_dir=None):
    """Lista diretórios de plugins instalados em ~/.gemini/config/plugins/ com plugin.json."""
    base_dir = plugins_dir or PLUGINS_DIR
    found = []
    if not os.path.isdir(base_dir):
        return found
    for entry in sorted(os.listdir(base_dir)):
        full = os.path.join(base_dir, entry)
        if os.path.isdir(full) and os.path.isfile(os.path.join(full, "plugin.json")):
            found.append((entry, full))
    # Garante Core primeiro na saída
    found.sort(key=lambda pair: (0 if pair[0] == CORE_PLUGIN_NAME else 1, pair[0]))
    return found


def _plugin_identity(plugin_dir):
    """(dono do repositório GitHub, autor) do plugin.json, em minúsculas; None no que faltar."""
    data = load_json(os.path.join(plugin_dir, "plugin.json"))
    if not isinstance(data, dict):
        return None, None
    repo = data.get("repository")
    if isinstance(repo, dict):
        repo = repo.get("url")
    owner = re.search(r"github\.com[/:]([^/\s]+)/", str(repo or ""), re.I)
    author = data.get("author")
    if isinstance(author, dict):
        author = author.get("name")
    author = str(author or "").strip().lower() or None
    return (owner.group(1).lower() if owner else None), author


def _own_plugins(installed_list, core_root=None):
    """Plugins do usuário: o Core, os monolíticos antigos e os que têm o mesmo dono de repositório
    GitHub ou o mesmo autor do Core. Os demais são de terceiros: o usuário não os edita."""
    owner, author = _plugin_identity(core_root or SELF_ROOT)
    if owner is None and author is None:
        owner, author = _plugin_identity(INSTALLED)
    own = {CORE_PLUGIN_NAME, *LEGACY_PLUGINS}
    for name, inst_dir in installed_list:
        p_owner, p_author = _plugin_identity(inst_dir)
        if (owner and p_owner == owner) or (author and p_author == author):
            own.add(name)
    return own


def _load_skillpack_state(state_path=None):
    """Lê ~/.gemini/skillpack.json. Retorna (dict_estado, erro_str, existe_bool)."""
    path = state_path or SKILLPACK_STATE
    if not os.path.isfile(path):
        return {
            "pack": "mine",
            "changed": None,
            "tlc_commit": None,
            "tlc_clone": None,
            "disabled_plugins": [],
        }, None, False
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, str(exc), True
    if not isinstance(data, dict) or data.get("pack") not in SKILLPACK_PACKS:
        return None, f'esperado objeto JSON com "pack" em {", ".join(SKILLPACK_PACKS)}', True
    disabled = data.get("disabled_plugins", [])
    if not isinstance(disabled, list) or not all(isinstance(p, str) for p in disabled):
        return None, '"disabled_plugins" deve ser uma lista de nomes de plugins', True
    return {
        "pack": data["pack"],
        "changed": data.get("changed"),
        "tlc_commit": data.get("tlc_commit"),
        "tlc_clone": data.get("tlc_clone"),
        "disabled_plugins": disabled,
    }, None, True


def _extract_version_commit(version):
    """Extrai o sufixo de commit em versões SemVer com build metadata (ex.: '0.1.0+790fa0e' -> '790fa0e')."""
    if not isinstance(version, str) or "+" not in version:
        return None
    commit = version.split("+", 1)[1].strip()
    return commit or None


def _intentionally_disabled_plugins(sp_state):
    """Conjunto de plugins desligados de propósito pelo pack atual do skillpack."""
    if not isinstance(sp_state, dict):
        return set()
    disabled = set(sp_state.get("disabled_plugins") or [])
    if sp_state.get("pack") == "mine":
        disabled.add(TLC_PLUGIN_NAME)
    return disabled


OWN_PLUGINS = _own_plugins(_discover_installed_plugins())
THIRD_PARTY_NOTES = {}  # plugin de terceiros -> problemas achados (resumidos em summarize_third_party)


def add_for(plugin, area, status, msg, fix=""):
    """Resultado de checagem de um plugin. Do usuário: entra como está. De terceiros: ❌/⚠️ vira nota
    resumida numa linha ℹ️ (detalhes no --json) e ✅ não é listado."""
    if plugin in OWN_PLUGINS:
        add(area, status, msg, fix)
    elif status in ("❌", "⚠️"):
        THIRD_PARTY_NOTES.setdefault(plugin, []).append(f"[{area}] {msg}")


VAULT = _detect_vault()


# ------------------------------------------------------------------ plugins

def _diff_files(cmp, prefix=""):
    out = [prefix + n for n in cmp.left_only + cmp.right_only + cmp.diff_files + cmp.funny_files]
    for name, sub in cmp.subdirs.items():
        out += _diff_files(sub, f"{prefix}{name}/")
    return out


def check_plugins():
    plugins_map = None
    code, out, _ = run([AGY, "plugin", "list", "--json"], timeout=30)
    if code == 0:
        try:
            plugins_map = {p.get("name"): p for p in json.loads(out)}
        except ValueError:
            plugins_map = None

    sp_state, sp_err, sp_exists = _load_skillpack_state()
    intentionally_disabled = _intentionally_disabled_plugins(sp_state)
    active_pack = sp_state["pack"] if sp_state else None

    installed_list = _discover_installed_plugins()
    installed_names = {name for name, _ in installed_list}
    if plugins_map is None:
        add("plugin", "❌", "não foi possível rodar `agy plugin list`", f"conferir o agy em {AGY}")
    elif CORE_PLUGIN_NAME not in plugins_map:
        clone = _detect_clone(CORE_PLUGIN_NAME) or f"{HOME}/Workspace/pessoal/{CORE_PLUGIN_NAME}"
        add("plugin", "❌", f"plugin {CORE_PLUGIN_NAME} não está instalado", f"agy plugin install {clone}")

    for old in LEGACY_PLUGINS:
        if old in installed_names or (plugins_map and old in plugins_map):
            add("plugin", "⚠️", f"plugin monolítico antigo `{old}` ainda instalado ao lado de `{CORE_PLUGIN_NAME}`",
                f"agy plugin uninstall {old}")

    for name, inst_dir in installed_list:
        if os.path.islink(inst_dir):
            add_for(name, "plugin", "❌", f"{name}: instalado via link simbólico (Antigravity ignora symlinks)",
                    f"remover o link e rodar `agy plugin install <clone-de-{name}>`")

        if plugins_map is not None:
            info = plugins_map.get(name)
            if not info:
                add_for(name, "plugin", "⚠️", f"{name} existe em {PLUGINS_DIR} mas não aparece em `agy plugin list`")
            elif not info.get("enabled"):
                if name in intentionally_disabled:
                    add("plugin", "ℹ️", f"plugin {name} desligado de propósito pelo skillpack (pack `{active_pack}`)")
                else:
                    add_for(name, "plugin", "⚠️" if name != CORE_PLUGIN_NAME else "❌",
                            f"plugin {name} instalado mas desligado", f"agy plugin enable {name}")
            else:
                add_for(name, "plugin", "✅", f"{name} ligado ({len(info.get('skills', []))} skills, "
                        f"{len(info.get('agents', []))} agentes)")

        clone = _detect_clone(name)
        if clone is None:
            if name == CORE_PLUGIN_NAME:
                add("plugin", "⚠️", f"clone de {name} não encontrado (esperado em ~/Workspace/pessoal/{name} ou ~/AI_Workspace/{name})",
                    "clonar o repositório para editar o plugin na fonte")
        else:
            changed = _diff_files(filecmp.dircmp(clone, inst_dir, ignore=COMPARE_IGNORED))
            if changed:
                add_for(name, "plugin", "⚠️", f"{name}: cópia instalada difere do clone em {len(changed)} arquivo(s): "
                        + ", ".join(changed[:5]), f"agy plugin install {clone}")
            else:
                add_for(name, "plugin", "✅", f"{name}: cópia instalada idêntica ao clone")

        code, out, err = run([AGY, "plugin", "validate", inst_dir, "--strict"], timeout=60)
        if code == 0:
            add_for(name, "plugin", "✅", f"{name}: agy plugin validate --strict passou")
        else:
            tail = (out + err).strip().splitlines()
            msg = tail[-1][:200] if tail else "erro desconhecido"
            add_for(name, "plugin", "❌", f"{name}: agy plugin validate --strict falhou: {msg}",
                    f"agy plugin validate {clone or inst_dir} --strict")

    check_skillpack(plugins_map, installed_names, sp_state, sp_err, sp_exists)


def check_skillpack(plugins_map, installed_names, sp_state, sp_err, sp_exists):
    """Verifica consistência entre ~/.gemini/skillpack.json e o plugin tlc-agy-pack."""
    if sp_err is not None:
        add("skillpack", "❌", f"{SKILLPACK_STATE}: arquivo de estado corrompido ({sp_err})",
            "corrigir ou remover o arquivo e rodar `agy-skillpack use mine`")
        return

    tlc_installed = TLC_PLUGIN_NAME in installed_names
    switcher_installed = SWITCHER_PLUGIN_NAME in installed_names
    if not sp_exists and not tlc_installed and not switcher_installed:
        return

    pack = sp_state["pack"]
    state_commit = sp_state.get("tlc_commit")
    commit_suffix = f" (tlc commit `{state_commit}`)" if state_commit else ""
    add("skillpack", "✅", f"pack ativo: `{pack}`{commit_suffix}")

    if sp_exists and not switcher_installed:
        add("skillpack", "⚠️", f"plugin `{SWITCHER_PLUGIN_NAME}` não está instalado",
            f"agy-skillpack use {pack}")

    if pack in ("tlc", "both"):
        if not tlc_installed:
            add("skillpack", "❌", f"pack `{pack}` exige `{TLC_PLUGIN_NAME}`, mas o plugin não está instalado",
                f"agy-skillpack use {pack}")
            return
        if plugins_map is not None:
            info = plugins_map.get(TLC_PLUGIN_NAME)
            if info and not info.get("enabled"):
                add("skillpack", "❌", f"pack `{pack}` espera `{TLC_PLUGIN_NAME}` ligado, mas está desligado",
                    f"agy-skillpack use {pack}")

    if tlc_installed:
        tlc_meta = load_json(os.path.join(PLUGINS_DIR, TLC_PLUGIN_NAME, "plugin.json")) or {}
        tlc_ver = tlc_meta.get("version")
        installed_commit = _extract_version_commit(tlc_ver)
        if state_commit:
            if installed_commit == state_commit:
                add("skillpack", "✅", f"{TLC_PLUGIN_NAME} bate com o commit `{state_commit}` de skillpack.json")
            else:
                severity = "❌" if pack in ("tlc", "both") else "⚠️"
                add("skillpack", severity,
                    f"{TLC_PLUGIN_NAME} instalado (versão `{tlc_ver or 'desconhecida'}`) difere do commit "
                    f"`{state_commit}` registrado em skillpack.json",
                    f"agy-skillpack use {pack}")
        else:
            add("skillpack", "⚠️",
                f"{TLC_PLUGIN_NAME} instalado (versão `{tlc_ver or 'desconhecida'}`) sem `tlc_commit` em skillpack.json",
                f"agy-skillpack use {pack}")


# ------------------------------------------------------------------ hooks de plugins

def _collect_hook_commands(node):
    """Todo valor de chave `command` do hooks.json, em qualquer nível de aninhamento."""
    if isinstance(node, dict):
        found = [v for k, v in node.items() if k == "command" and isinstance(v, str)]
        for v in node.values():
            found += _collect_hook_commands(v)
        return found
    if isinstance(node, list):
        return [c for item in node for c in _collect_hook_commands(item)]
    return []


def check_plugin_hooks():
    for name, inst_dir in _discover_installed_plugins():
        path = os.path.join(inst_dir, "hooks.json")
        if not os.path.isfile(path):
            continue
        data = load_json(path)
        if not isinstance(data, dict):
            add_for(name, "hooks", "❌", f"{name}: hooks.json não é JSON válido — nenhum hook do plugin dispara",
                    f"corrigir hooks.json no clone de {name} e reinstalar")
            continue
        scripts = sorted({m for c in _collect_hook_commands(data) for m in re.findall(r"\./hooks/[\w.-]+", c)})
        missing = [s for s in scripts if not os.path.isfile(os.path.join(inst_dir, *s[2:].split("/")))]
        if missing:
            add_for(name, "hooks", "❌", f"{name}: hooks.json cita script inexistente: {', '.join(missing)}",
                    f"restaurar o script em hooks/ no clone de {name} e reinstalar")
        else:
            enabled = sum(1 for v in data.values() if isinstance(v, dict) and v.get("enabled", True))
            disabled = sum(1 for v in data.values() if isinstance(v, dict) and not v.get("enabled", True))
            suffix = f" ({enabled} ativo(s), {disabled} desligado(s))" if disabled else f" ({enabled} ativo(s))"
            add_for(name, "hooks", "✅", f"{name}: hooks.json válido{suffix} e {len(scripts)} script(s) existem")


# ------------------------------------------------------------------ MCP / vault

def _vault_has_mcp_token(vault_path):
    data_path = os.path.join(vault_path, ".obsidian", "plugins", "mcp-tools-istefox", "data.json")
    data = load_json(data_path)
    if not isinstance(data, dict):
        return False
    transport = data.get("mcpTransport")
    if not isinstance(transport, dict):
        return False
    if transport.get("bearerToken"):
        return True
    tokens = transport.get("tokens") or []
    return bool(tokens and isinstance(tokens[0], dict) and tokens[0].get("token"))


def check_mcp_vault():
    cfg = load_json(MCP_CONFIG)
    srv = None
    if isinstance(cfg, dict):
        servers = cfg.get("mcpServers", {})
        if isinstance(servers, dict):
            srv = servers.get("obsidian") or servers.get("mcp-tools-istefox")

    vault_token = _vault_has_mcp_token(VAULT)
    cfg_token = bool(srv and (srv.get("headers") or {}).get("Authorization"))

    if cfg_token:
        add("mcp", "✅", "MCP do Obsidian configurado em mcp_config.json, com token")
    elif vault_token:
        add("mcp", "✅", "token do MCP disponível no plugin do vault (vault.py consegue conectar ao Obsidian)")
        if cfg is not None and not srv:
            add("mcp", "⚠️", f"{MCP_CONFIG} não declara `mcp-tools-istefox` (sessão nativa do agy fica sem MCP direto)",
                f"adicionar `mcp-tools-istefox` em {MCP_CONFIG} se quiser MCP nativo")
    elif cfg is None:
        add("mcp", "⚠️", f"{MCP_CONFIG} ausente e nenhum token encontrado no plugin do vault: vault.py usará o disco",
            "configurar o plugin mcp-tools-istefox no Obsidian ou criar mcp_config.json")
    else:
        add("mcp", "⚠️", "MCP do Obsidian sem token configurado (vault.py usará o disco)",
            f"acrescentar o header Authorization em {MCP_CONFIG} ou habilitar mcp-tools-istefox no vault")

    code, out, _ = run([sys.executable, VAULT_PY, "status"], timeout=20)
    if code == 0 and "MCP ativo" in out:
        add("mcp", "✅", "servidor MCP responde (vault.py status)")
    else:
        add("mcp", "⚠️", "servidor MCP não responde: o vault.py vai usar o disco",
            "abrir o Obsidian (o plugin sobe o servidor)")

    if not os.path.isdir(VAULT):
        add("vault", "❌", f"vault não encontrado em {VAULT}")
        return

    code, out, _ = run([sys.executable, VAULT_PY, "links", "--limit", "50"], timeout=90)
    broken = re.search(r'"total_broken_links":(\d+)', out)
    orphans = re.search(r'"total_orphaned":(\d+)', out)
    if broken:
        n = int(broken.group(1))
        add("vault", "✅" if n == 0 else "⚠️", f"{n} link(s) quebrado(s) no vault",
            "" if n == 0 else "rodar `vault.py links` e corrigir")
    else:
        m = re.search(r"== links quebrados ==(.*?)(?:== notas órfãs ==|$)", out, re.S)
        if m:
            lines = [l for l in m.group(1).strip().splitlines() if l.strip()]
            n = len(lines)
            add("vault", "✅" if n == 0 else "⚠️", f"{n} link(s) quebrado(s) no vault",
                "" if n == 0 else "rodar `vault.py links` e corrigir")
    if orphans:
        n = int(orphans.group(1))
        add("vault", "✅" if n == 0 else "⚠️", f"{n} nota(s) órfã(s) no vault",
            "" if n == 0 else "linkar a partir da nota-mapa da pasta")
    else:
        m = re.search(r"== notas órfãs ==(.*)$", out, re.S)
        if m:
            lines = [l for l in m.group(1).strip().splitlines() if l.strip()]
            n = len(lines)
            add("vault", "✅" if n == 0 else "⚠️", f"{n} nota(s) órfã(s) no vault",
                "" if n == 0 else "linkar a partir da nota-mapa da pasta")


# ------------------------------------------------------------------ skills e agentes

def _discover_standalone_skills():
    """Lista nomes de skills standalone em ~/.agents/skills/ (symlinks ou pastas reais)."""
    names = set()
    if not os.path.isdir(STANDALONE_SKILLS_DIR):
        return names
    for entry in os.listdir(STANDALONE_SKILLS_DIR):
        full = os.path.join(STANDALONE_SKILLS_DIR, entry)
        if os.path.isdir(full) and os.path.isfile(os.path.join(full, "SKILL.md")):
            names.add(entry)
    return names


def check_skills_and_agents():
    installed_list = _discover_installed_plugins()
    if not installed_list:
        return

    global_skills = {}
    global_agents = {}

    for plugin_name, inst_dir in installed_list:
        skill_dirs = sorted(
            glob.glob(f"{inst_dir}/skills/*")
            + glob.glob(f"{inst_dir}/projetos/*/skills/*")
            + glob.glob(f"{inst_dir}/projects/*/skills/*")
        )
        local_names = {}
        for entry in skill_dirs:
            base = os.path.basename(entry)
            skill_md = os.path.join(entry, "SKILL.md")
            if not os.path.isfile(skill_md):
                continue
            fm = frontmatter(skill_md)
            name_m = re.search(r"^name:\s*(\S+)", fm, re.M) if fm else None
            if not fm or not name_m or not re.search(r"^description:\s*\S", fm, re.M):
                add_for(plugin_name, "skills", "❌", f"{skill_md}: frontmatter sem name/description",
                        "corrigir o cabeçalho YAML")
            elif name_m.group(1) != base:
                add_for(plugin_name, "skills", "⚠️", f"{skill_md}: name `{name_m.group(1)}` diferente da pasta `{base}`")
            rel_entry = os.path.relpath(entry, inst_dir).replace("\\", "/")
            local_names.setdefault(base, []).append(rel_entry)
            if not rel_entry.startswith(("projetos/", "projects/")):
                global_skills.setdefault(base, []).append(plugin_name)
        for k, v in local_names.items():
            if len(v) > 1:
                add_for(plugin_name, "skills", "⚠️", f"{plugin_name}: skill `{k}` duplicada em {', '.join(v)}",
                        "manter uma só")
        add_for(plugin_name, "skills", "✅", f"{plugin_name}: {len(local_names)} skill(s) com frontmatter válido")

        if plugin_name == CORE_PLUGIN_NAME:
            if os.path.isfile(f"{inst_dir}/shared/regras.md"):
                add("skills", "✅", "regras comuns (shared/regras.md) presentes")
            else:
                add("skills", "❌", "regras comuns ausentes: todas as skills apontam para elas",
                    "restaurar shared/regras.md no clone e reinstalar")

        # Verifica caminhos ~/.gemini/config/plugins/<qualquer-plugin>/... citados nos markdowns
        missing = set()
        for md in glob.glob(f"{inst_dir}/**/*.md", recursive=True):
            with open(md, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            for target_plugin, rel in re.findall(r"~/\.gemini/config/plugins/([\w-]+)(/[\w./-]+)", text):
                rel = rel.rstrip(".")
                if "<" in rel or "*" in rel:
                    continue
                if target_plugin in LEGACY_PLUGINS:
                    continue  # menções documentais de migração (ex.: README)
                target_inst = os.path.join(PLUGINS_DIR, target_plugin) + rel
                target_self = (SELF_ROOT + rel) if target_plugin == CORE_PLUGIN_NAME else ""
                if not (os.path.exists(target_inst) or (target_self and os.path.exists(target_self))):
                    missing.add(f"{plugin_name}:{os.path.relpath(md, inst_dir)} → {target_plugin}{rel}")
        if missing:
            add_for(plugin_name, "skills", "❌", f"{plugin_name}: caminho de plugin citado que não existe: "
                    + "; ".join(sorted(missing)[:6]), "corrigir o caminho")
        else:
            add_for(plugin_name, "skills", "✅", f"{plugin_name}: todo caminho de plugin citado existe")

        # Agentes
        agent_files = sorted(glob.glob(f"{inst_dir}/agents/*.md"))
        bad = []
        for path in agent_files:
            fm = frontmatter(path) or ""
            base = os.path.basename(path)
            agent_id = os.path.splitext(base)[0]
            global_agents.setdefault(agent_id, []).append(plugin_name)
            model = re.search(r"^model:\s*(\S+)", fm, re.M)
            tools = re.findall(r"^\s+-\s+(\S+)", fm.split("tools:", 1)[1], re.M) if "tools:" in fm else []
            if model and model.group(1) not in MODEL_TIERS:
                bad.append(f"{base}: model `{model.group(1)}` não é nível ({', '.join(sorted(MODEL_TIERS))})")
            unknown = [t for t in tools if t not in AGENT_TOOLS]
            if unknown:
                bad.append(f"{base}: ferramenta fora do registro ({', '.join(unknown)})")
            if "send_message" not in tools:
                bad.append(f"{base}: sem send_message (o agente não consegue responder)")
            if not re.search(r"^subagent:\s*true", fm, re.M):
                bad.append(f"{base}: sem `subagent: true`")
        if bad:
            add_for(plugin_name, "agentes", "❌", f"{plugin_name}: " + "; ".join(bad[:6]),
                    "corrigir o frontmatter no clone e reinstalar")
        else:
            add_for(plugin_name, "agentes", "✅",
                    f"{plugin_name}: {len(agent_files)} agente(s) com nível, ferramentas do registro e send_message")

    # Colisões entre plugins instalados lado a lado: erro quando envolve plugin do usuário;
    # só entre plugins de terceiros, informativo (o usuário não edita esses plugins).
    for kind, area, table in (("skill", "skills", global_skills), ("agente", "agentes", global_agents)):
        collisions = {k: v for k, v in table.items() if len(v) > 1}
        mine = {k: v for k, v in collisions.items() if any(p in OWN_PLUGINS for p in v)}
        theirs = {k: v for k, v in collisions.items() if k not in mine}
        if mine:
            desc = "; ".join(f"`{k}` ({', '.join(v)})" for k, v in sorted(mine.items()))
            add(area, "❌", f"colisão de {kind} entre plugins instalados: {desc}",
                f"manter cada nome de {kind} em apenas um plugin")
        if theirs:
            desc = "; ".join(f"`{k}` ({', '.join(v)})" for k, v in sorted(theirs.items()))
            add(area, "ℹ️", f"colisão de {kind} só entre plugins de terceiros: {desc} — apenas informativo")

    # Sobreposição com skills standalone em ~/.agents/skills (informativo, nunca erro)
    standalone = _discover_standalone_skills()
    overlap = sorted(set(global_skills.keys()) & standalone)
    if overlap:
        preview = ", ".join(overlap[:8]) + (f" (+{len(overlap) - 8})" if len(overlap) > 8 else "")
        add("skills", "ℹ️",
            f"{len(overlap)} skill(s) de plugin também existem em ~/.agents/skills ({preview}) — apenas informativo (standalone mantido intacto)")


# ------------------------------------------------------------------ extensões de plugins

def check_plugin_extensions():
    """Executa ganchos opcionais `shared/doctor_ext.py --json` dos plugins do usuário instalados
    (código de plugin de terceiros não é executado)."""
    for plugin_name, inst_dir in _discover_installed_plugins():
        if plugin_name not in OWN_PLUGINS:
            continue
        ext = os.path.join(inst_dir, "shared", "doctor_ext.py")
        if not os.path.isfile(ext):
            continue
        code, out, err = run([sys.executable, ext, "--json"], timeout=90)
        try:
            items = json.loads(out)
            if not isinstance(items, list):
                raise ValueError("JSON não é lista")
            for item in items:
                if isinstance(item, dict) and {"area", "status", "msg"} <= set(item):
                    add(item["area"], item["status"], item["msg"], item.get("fix", ""))
        except ValueError:
            detail = (err or out).strip().splitlines()
            add(f"ext:{plugin_name}", "❌",
                f"extensão {ext} retornou saída inválida (exit {code}): " + (detail[-1][:160] if detail else ""))


# ------------------------------------------------------------------ plugins de terceiros

def summarize_third_party():
    """Uma linha ℹ️ para os plugins de terceiros; os problemas deles nunca mudam o código de saída."""
    third = [name for name, _ in _discover_installed_plugins() if name not in OWN_PLUGINS]
    if not third:
        return
    if THIRD_PARTY_NOTES:
        parts = ", ".join(f"{n} ({len(v)})" for n, v in sorted(THIRD_PARTY_NOTES.items()))
        add("terceiros", "ℹ️",
            f"{len(third)} plugin(s) de terceiros fora do escopo; avisos em {len(THIRD_PARTY_NOTES)}: {parts}"
            " — apenas informativo (detalhes em `doctor.py --json`)")
        results[-1]["details"] = dict(sorted(THIRD_PARTY_NOTES.items()))
    else:
        add("terceiros", "ℹ️", f"{len(third)} plugin(s) de terceiros fora do escopo, sem avisos")


# ------------------------------------------------------------------ segredos

def check_secrets():
    sec = f"{HOME}/.secrets"
    if os.path.isdir(sec):
        if os.name != "nt":
            loose = [p for p in [sec] + glob.glob(f"{sec}/**", recursive=True)
                     if os.path.isdir(p) and stat.S_IMODE(os.stat(p).st_mode) & 0o077]
            add("segredos", "❌" if loose else "✅",
                f"diretórios em ~/.secrets acessíveis por outros usuários: {', '.join(loose)}" if loose
                else "~/.secrets restrito ao dono", "chmod 700 nos diretórios" if loose else "")
        else:
            add("segredos", "✅", "~/.secrets presente")
    downloads = glob.glob(f"{HOME}/Downloads/client_secret*.json") + glob.glob(f"{HOME}/Downloads/*credentials*.json")
    if downloads:
        add("segredos", "⚠️", f"{len(downloads)} credencial(is) solta(s) em ~/Downloads", "mover para ~/.secrets ou apagar")
    if os.name != "nt" and os.path.isfile(MCP_CONFIG) and stat.S_IMODE(os.stat(MCP_CONFIG).st_mode) & 0o077:
        add("segredos", "⚠️", f"{MCP_CONFIG} (guarda o token do MCP) legível por outros usuários", f"chmod 600 {MCP_CONFIG}")
    cfg = f"{HOME}/.gemini/config/config.json"
    if os.path.isfile(cfg):
        code, out, _ = run([sys.executable, SCAN_PY, os.path.dirname(cfg), "--json"], timeout=120)
        try:
            found = [f for f in json.loads(out)["findings"]
                     if f["level"] == "ERRO" and f["where"] == os.path.basename(cfg)]
        except (ValueError, KeyError):
            found = []
        if found:
            rules = sorted({f["rule"] for f in found})
            add("segredos", "⚠️", f"{cfg}: {len(found)} segredo(s) em texto puro ({', '.join(rules)})",
                "rotacionar a credencial e limpar a entrada (valor não exibido)")


def main():
    for fn in (check_plugins, check_plugin_hooks, check_mcp_vault, check_skills_and_agents, check_plugin_extensions,
               check_secrets, summarize_third_party):
        try:
            fn()
        except Exception as exc:  # um bloco quebrado não pode esconder os outros
            add(fn.__name__, "❌", f"a própria checagem falhou: {exc}")
    if "--json" in sys.argv:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        order = {"❌": 0, "⚠️": 1, "ℹ️": 2, "✅": 3}
        n = {s: sum(r["status"] == s for r in results) for s in order}
        info_part = f", {n['ℹ️']} info" if n["ℹ️"] else ""
        print(f"doctor — {n['❌']} quebrado(s), {n['⚠️']} atenção{info_part}, {n['✅']} ok\n")
        for r in sorted(results, key=lambda r: order.get(r["status"], 9)):
            print(f"{r['status']} [{r['area']}] {r['msg']}" + (f"\n     → {r['fix']}" if r["fix"] else ""))
    sys.exit(1 if any(r["status"] == "❌" for r in results) else 0)


if __name__ == "__main__":
    main()
