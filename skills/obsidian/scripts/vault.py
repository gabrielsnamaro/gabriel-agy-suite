#!/usr/bin/env python3
"""Acesso ao vault Obsidian: MCP mcp-tools-istefox por HTTP, com fallback para disco.

Por padrão conhece apenas o vault pessoal `main` (e cai para o `obsidian.json` do sistema se
necessário). Vaults extras opcionais por máquina podem ser registrados em
`~/.config/obsidian-vaults.json` (ou no caminho da env `OBSIDIAN_VAULTS_CONFIG`), sem acoplar
caminhos externos neste repositório.

Exemplo de `~/.config/obsidian-vaults.json`:
  {
    "default": "main",
    "vaults": {
      "work": {
        "paths": ["~/Knowledge/Work_Vault"],
        "cwd_markers": ["work-projects"]
      }
    }
  }

Uso:
  vault.py [--vault <nome>|auto|<caminho>] <comando> ...
  vault.py read <caminho> [--part <heading>]
  vault.py search <termo> [--limit N] [--semantic]
  vault.py write <caminho> (--from <arquivo> | --stdin)
  vault.py append <caminho> (--from <arquivo> | --stdin)
  vault.py patch <caminho> --heading <h> (--from <arquivo> | --stdin) [--mode append|prepend|replace]
                                    # seção inexistente é criada no fim do corpo, antes do `## History`/`## Histórico`
  vault.py ls [<pasta>] [--limit N]
  vault.py outline <caminho>
  vault.py links [--limit N]        # links quebrados + notas órfãs
  vault.py backlinks <caminho>
  vault.py tags [--limit N]
  vault.py overview
  vault.py status                   # diz qual vault e qual via estão ativos (MCP ou disco)
  vault.py use [<nome>|auto|<caminho>] [--sync-mcp]
  vault.py toggle [--sync-mcp]      # alterna entre os vaults registrados

Os caminhos são relativos à raiz do vault selecionado. O token nunca é impresso.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

for _stream in (sys.stdout, sys.stderr, sys.stdin):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


ACTIVE_VAULT_FILE = os.path.expanduser(
    os.environ.get("OBSIDIAN_ACTIVE_VAULT_FILE", "~/Knowledge/.active_vault")
)
VAULTS_CONFIG_FILE = os.path.expanduser(
    os.environ.get("OBSIDIAN_VAULTS_CONFIG", "~/.config/obsidian-vaults.json")
)
DEFAULT_MAIN_PATHS = [
    os.path.expanduser("~/Knowledge/Main_Vault/Main Vault"),
    os.path.expanduser("~/Documents/Base_de_Conhecimento"),
]


def _load_vault_registry():
    """Carrega o registro de vaults: `main` embutido + vaults extras de ~/.config/obsidian-vaults.json."""
    candidates = {"main": list(DEFAULT_MAIN_PATHS)}
    cwd_markers = {}
    default_name = "main"

    try:
        with open(VAULTS_CONFIG_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = None

    if isinstance(data, dict):
        raw_vaults = data.get("vaults")
        if isinstance(raw_vaults, dict):
            for raw_name, entry in raw_vaults.items():
                name = str(raw_name).strip().lower()
                if not name or name == "auto":
                    continue
                paths = []
                markers = []
                if isinstance(entry, str):
                    paths = [os.path.expanduser(entry)]
                elif isinstance(entry, list):
                    paths = [os.path.expanduser(str(p)) for p in entry if str(p).strip()]
                elif isinstance(entry, dict):
                    raw_paths = entry.get("paths")
                    if isinstance(raw_paths, str):
                        paths = [os.path.expanduser(raw_paths)]
                    elif isinstance(raw_paths, list):
                        paths = [os.path.expanduser(str(p)) for p in raw_paths if str(p).strip()]
                    elif isinstance(entry.get("path"), str):
                        paths = [os.path.expanduser(entry["path"])]
                    raw_markers = entry.get("cwd_markers")
                    if isinstance(raw_markers, list):
                        markers = [str(m).strip().lower() for m in raw_markers if str(m).strip()]
                if paths:
                    candidates[name] = paths
                if markers:
                    cwd_markers[name] = tuple(markers)
        raw_default = data.get("default")
        if isinstance(raw_default, str) and raw_default.strip().lower() in candidates:
            default_name = raw_default.strip().lower()

    return default_name, candidates, cwd_markers


DEFAULT_VAULT_NAME, VAULT_CANDIDATES, VAULT_CWD_MARKERS = _load_vault_registry()


def _obsidian_config_vault():
    """Procura o vault aberto (ou primeiro válido) nos arquivos de estado do Obsidian."""
    cfg_paths = [
        os.path.expanduser("~/.config/obsidian/obsidian.json"),
        os.path.expanduser("~/.var/app/md.obsidian.Obsidian/config/obsidian/obsidian.json"),
    ]
    first_valid = None
    for cfg_path in cfg_paths:
        try:
            with open(cfg_path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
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
    return first_valid


def _named_vault_path(name):
    """Resolve o caminho de um vault registrado pelo nome."""
    candidates = VAULT_CANDIDATES.get(name, [])
    for candidate in candidates:
        if os.path.isdir(candidate):
            return candidate
    if candidates:
        return candidates[0]
    return None


def _read_active_mode():
    """Lê o modo gravado no arquivo de toggle (`main`, nome registrado, `auto` ou caminho)."""
    try:
        with open(ACTIVE_VAULT_FILE, encoding="utf-8") as fh:
            value = fh.read().strip()
            if value:
                return value
    except OSError:
        pass
    return "auto"


def _auto_detect_vault_name():
    """Detecta o vault conforme o diretório atual (quando modo = `auto`)."""
    cwd = os.getcwd().replace("\\", "/").lower()
    parts = [p for p in cwd.split("/") if p]
    for name, markers in VAULT_CWD_MARKERS.items():
        if any(any(marker in part for marker in markers) for part in parts):
            path = _named_vault_path(name)
            if path and os.path.isdir(path):
                return name
    return DEFAULT_VAULT_NAME


def _resolve_vault(override=None):
    """Resolve (nome, caminho, modo_origem) do vault ativo."""
    spec = (override or "").strip()
    source = "cli"
    if not spec:
        env_vault = (os.environ.get("OBSIDIAN_VAULT") or "").strip()
        if env_vault:
            spec = env_vault
            source = "env"
        else:
            spec = _read_active_mode()
            source = "file" if os.path.exists(ACTIVE_VAULT_FILE) else "default"

    low = spec.lower()
    if low == "auto":
        name = _auto_detect_vault_name()
        path = _named_vault_path(name)
        if path and os.path.isdir(path):
            return name, path, f"auto ({source})"
        from_cfg = _obsidian_config_vault()
        if from_cfg:
            return "custom", from_cfg, f"obsidian.json ({source})"
        fallback = (
            os.path.expanduser("~/Documents/Base_de_Conhecimento")
            if os.name == "nt"
            else os.path.expanduser("~/Knowledge/Main_Vault/Main Vault")
        )
        return name, fallback, f"auto ({source})"

    if low in VAULT_CANDIDATES:
        return low, _named_vault_path(low), f"{low} ({source})"

    expanded = os.path.abspath(os.path.expanduser(spec))
    for name, candidates in VAULT_CANDIDATES.items():
        if any(os.path.abspath(c) == expanded for c in candidates):
            return name, expanded, f"{name} ({source})"
    return "custom", expanded, f"custom ({source})"


VAULT_NAME, VAULT, VAULT_MODE = _resolve_vault()
MCP_CONFIG = os.path.expanduser("~/.gemini/config/mcp_config.json")
MCP_CONFIGS = [MCP_CONFIG]
BROKER_URL = "http://127.0.0.1:27200/mcp"
TIMEOUT = 15
# O MCP corta a leitura em 100 KB (Settings → MCP Connector); a folga cobre os acentos.
MCP_READ_LIMIT = 90 * 1024
# O corpo da nota é a base de conhecimento; seção nova entra antes destas, nunca depois.
BODY_END_HEADINGS = ("Histórico", "Relacionados", "History", "Related")


class WriteNotConfirmed(Exception):
    """O MCP aceitou a escrita, mas a nota relida no disco não a mostra. Não é falha de conexão:
    cair para o disco gravaria de novo e duplicaria a seção. Quem chama confere a nota à mão."""


def _vault_plugin_mcp_settings(vault_path):
    """Lê URLs e token diretamente do plugin mcp-tools-istefox dentro do vault. Nunca imprime o token."""
    data_path = os.path.join(
        vault_path, ".obsidian", "plugins", "mcp-tools-istefox", "data.json"
    )
    try:
        with open(data_path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    transport = data.get("mcpTransport") if isinstance(data, dict) else None
    if not isinstance(transport, dict):
        return None
    raw_token = transport.get("bearerToken")
    if not raw_token:
        tokens = transport.get("tokens") or []
        if tokens and isinstance(tokens[0], dict):
            raw_token = tokens[0].get("token")
    if not raw_token:
        return None
    token = raw_token if raw_token.startswith("Bearer ") else f"Bearer {raw_token}"
    urls = []
    env_url = os.environ.get("OBSIDIAN_MCP_URL")
    if env_url:
        urls.append(env_url)
    else:
        urls.append(BROKER_URL)
        live_port = transport.get("livePort") or transport.get("port")
        if live_port:
            direct = f"http://127.0.0.1:{live_port}/mcp"
            if direct not in urls:
                urls.append(direct)
    return urls, token, data_path


def _mcp_settings():
    """Lê URLs, token e arquivo de origem da configuração do MCP. Nunca imprime o token."""
    from_plugin = _vault_plugin_mcp_settings(VAULT)
    if from_plugin:
        return from_plugin

    server_keys = ("mcp-tools-istefox", "obsidian")
    for cfg_path in MCP_CONFIGS:
        try:
            with open(cfg_path, encoding="utf-8") as fh:
                cfg = json.load(fh)
        except (OSError, ValueError):
            continue
        servers = cfg.get("mcpServers", {})
        for key in server_keys:
            srv = servers.get(key)
            if srv and isinstance(srv, dict):
                token = (srv.get("headers") or {}).get("Authorization")
                url = (
                    os.environ.get("OBSIDIAN_MCP_URL")
                    or srv.get("serverUrl")
                    or srv.get("url")
                    or "http://127.0.0.1:27201/mcp"
                )
                if token:
                    return [url], token, cfg_path
    return (
        [os.environ.get("OBSIDIAN_MCP_URL", "http://127.0.0.1:27201/mcp")],
        None,
        MCP_CONFIGS[0],
    )


def _token():
    """Lê o Bearer da configuração de MCP. Nunca imprime o valor."""
    return _mcp_settings()[1]


MCP_URL = _mcp_settings()[0][0]


def _mcp_request(url, tok, tool, args):
    payload = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
         "params": {"name": tool, "arguments": args}}
    ).encode()
    req = urllib.request.Request(
        url, data=payload, method="POST",
        headers={"Authorization": tok, "Content-Type": "application/json",
                 "Accept": "application/json, text/event-stream"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode()
    except (urllib.error.URLError, OSError) as exc:
        raise RuntimeError(f"MCP indisponível em {url}: {exc}") from exc
    # resposta pode vir como SSE (`data: {...}`)
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise RuntimeError("resposta do MCP ilegível")
    data = json.loads(match.group())
    if "error" in data:
        raise RuntimeError(f"MCP: {data['error'].get('message', data['error'])}")
    result = data.get("result", {})
    if result.get("isError"):
        raise RuntimeError(f"MCP: {result}")
    parts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
    return "\n".join(parts) if parts else json.dumps(result, ensure_ascii=False)


def mcp(tool, **args):
    """Chama uma ferramenta do MCP (tenta broker e porta direta do vault). Devolve texto, ou levanta RuntimeError."""
    urls, tok, _src = _mcp_settings()
    if not tok:
        raise RuntimeError(f"token do MCP não encontrado (plugin do vault nem {MCP_CONFIGS})")
    last_exc = None
    for url in urls:
        try:
            return _mcp_request(url, tok, tool, args)
        except RuntimeError as exc:
            last_exc = exc
            if "MCP indisponível" not in str(exc):
                raise
    raise last_exc


def disk(path):
    full = os.path.normpath(os.path.join(VAULT, path))
    if os.path.commonpath([os.path.abspath(full), os.path.abspath(VAULT)]) != os.path.abspath(VAULT):
        raise RuntimeError("caminho fora do vault")
    return full


def warn_fallback(exc):
    print(f"[aviso] usando o disco em vez do MCP ({exc}). "
          "Índices e links do plugin não são recalculados.", file=sys.stderr)


def read_input(args):
    if args.stdin:
        return sys.stdin.read()
    if args.from_file:
        with open(args.from_file, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    raise SystemExit("faltou --from <arquivo> ou --stdin")


# ---------------------------------------------------------------- texto da nota

def _disk_text(path):
    with open(disk(path), encoding="utf-8") as fh:
        return fh.read()


def _disk_size(path):
    try:
        return os.path.getsize(disk(path))
    except OSError:
        return 0


def _note_text(path):
    """Texto inteiro da nota, lido do disco. Pelo MCP a leitura corta em 100 KB, e numa nota maior
    um título depois do corte parecia não existir e duplicava a seção no fim."""
    try:
        return _disk_text(path)
    except OSError:
        return mcp("get_vault_file", path=path)


def _headings(text):
    """(início, fim da linha, nível, título) de cada título, sem os de dentro de bloco de código
    cercado: um `# comentário` num bloco bash não é seção."""
    found, fence, pos = [], None, 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence):
                fence = None
        elif stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
        else:
            match = re.match(r"(#{1,6})[ \t]+(.+?)[ \t]*$", line.rstrip("\r\n"))
            if match:
                found.append((pos, pos + len(line), len(match.group(1)), match.group(2)))
        pos += len(line)
    return found


def _find_heading(text, heading, max_level=6):
    """(início, fim do título, nível, título, fim da seção) do primeiro título com esse texto, ou
    None. Aceita o caminho `Pai::Filho` do MCP. A seção vai até o próximo título de nível igual ou
    maior, como no patch do MCP."""
    items = _headings(text)
    low, high, parent_level, found = 0, len(text), 0, None
    for part in (p.strip() for p in heading.split("::")):
        found = None
        for i, (start, end, level, title) in enumerate(items):
            if low <= start < high and title == part and parent_level < level <= max_level:
                stop = next((s for s, _, lvl, _ in items[i + 1:] if lvl <= level), len(text))
                found = (start, end, level, title, stop)
                break
        if not found:
            return None
        low, high, parent_level = found[1], found[4], found[2]
    return found


def _with_new_section(text, heading, content):
    """Seção nova entra no fim do corpo, antes do `## History` / `## Histórico` (ou `## Relacionados`)."""
    if "::" in heading:
        raise SystemExit(f"título '{heading}' não encontrado (caminho com '::' não cria seção)")
    block = f"## {heading.strip()}\n\n{content.strip()}\n\n"
    for name in BODY_END_HEADINGS:
        anchor = None if name == heading.strip() else _find_heading(text, name, max_level=2)
        if anchor:
            return text[:anchor[0]] + block + text[anchor[0]:]
    return text.rstrip("\n") + "\n\n" + block.rstrip("\n") + "\n"


def _patched_text(text, heading, content, mode):
    """O mesmo patch do MCP, feito no texto (quando o MCP não responde)."""
    found = _find_heading(text, heading)
    if not found:
        return _with_new_section(text, heading, content)
    head_end, stop = found[1], found[4]
    body, payload = text[head_end:stop].strip("\n"), content.strip("\n")
    if mode == "replace" or not body:
        new = payload
    elif mode == "prepend":
        new = payload + "\n" + body
    else:
        new = body + "\n" + payload
    return text[:head_end] + "\n" + new + ("\n\n" if stop < len(text) else "\n") + text[stop:]


def _confirm(path, check, what):
    """Relê a nota no disco (a escrita do Obsidian pode levar um instante)."""
    for _ in range(4):
        if check(_note_text(path)):
            return
        time.sleep(0.5)
    raise WriteNotConfirmed(
        f"{what}: o MCP aceitou a escrita, mas a nota relida no disco não a mostra. "
        f"Conferir '{path}' à mão antes de repetir (repetir às cegas duplica a seção).")


# ---------------------------------------------------------------- comandos

def cmd_read(args):
    if not args.part and _disk_size(args.path) > MCP_READ_LIMIT:
        print(_disk_text(args.path))
        print("[aviso] nota acima de ~100 KB: lida inteira do disco, porque o MCP corta a leitura. "
              "Para uma seção só, usar --part.", file=sys.stderr)
        return
    try:
        if args.part:
            print(mcp("get_vault_file_partial", filename=args.path, mode="heading",
                      target=args.part))
        else:
            print(mcp("get_vault_file", path=args.path))
    except RuntimeError as exc:
        warn_fallback(exc)
        text = _disk_text(args.path)
        if not args.part:
            print(text)
            return
        found = _find_heading(text, args.part)
        if not found:
            raise SystemExit(f"seção '{args.part}' não encontrada em {args.path}")
        print(text[found[0]:found[4]])


def cmd_search(args):
    tool = "search_vault_smart" if args.semantic else "search_vault_simple"
    try:
        print(mcp(tool, query=args.query, limit=args.limit))
    except RuntimeError as exc:
        warn_fallback(exc)
        hits = 0
        for root, dirs, files in os.walk(VAULT):
            dirs[:] = [d for d in dirs if d != ".obsidian"]
            for name in files:
                if not name.endswith(".md"):
                    continue
                full = os.path.join(root, name)
                try:
                    with open(full, encoding="utf-8", errors="replace") as fh:
                        body = fh.read()
                except OSError:
                    continue
                if args.query.lower() in body.lower():
                    rel = os.path.relpath(full, VAULT).replace("\\", "/")
                    idx = body.lower().index(args.query.lower())
                    print(f"{rel}: ...{body[max(0, idx - 60):idx + 80]}...".replace("\n", " "))
                    hits += 1
                    if hits >= args.limit:
                        return


def cmd_write(args):
    content = read_input(args)
    try:
        mcp("create_vault_file", path=args.path, content=content)
        print(f"escrito via MCP: {args.path}")
    except RuntimeError as exc:
        warn_fallback(exc)
        full = disk(args.path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(content)
        print(f"escrito no disco: {args.path}")


def cmd_append(args):
    content = read_input(args)
    try:
        mcp("append_to_vault_file", path=args.path, content=content)
        print(f"anexado via MCP: {args.path}")
    except RuntimeError as exc:
        warn_fallback(exc)
        with open(disk(args.path), "a", encoding="utf-8") as fh:
            fh.write(content)
        print(f"anexado no disco: {args.path}")


def cmd_patch(args):
    content = read_input(args)
    op = {"append": "append", "prepend": "prepend", "replace": "replace"}[args.mode]
    snippet = content.strip().splitlines()[0][:60] if content.strip() else ""
    try:
        text = _note_text(args.path)
        if not _find_heading(text, args.heading):
            # Seção inexistente: monta no fim do corpo e grava a nota inteira pelo MCP.
            mcp("create_vault_file", path=args.path,
                content=_with_new_section(text, args.heading, content))
            _confirm(args.path, lambda t: _find_heading(t, args.heading) is not None, "seção nova")
            print(f"seção '{args.heading}' criada no fim do corpo via MCP (confirmado): {args.path}")
            return
        mcp("patch_vault_file", path=args.path, content=content, operation=op,
            target=args.heading, targetType="heading")
        if snippet:
            _confirm(args.path, lambda t: snippet in t, "patch")
        print(f"seção '{args.heading}' atualizada via MCP (confirmado): {args.path}")
    except RuntimeError as exc:
        warn_fallback(exc)
        new_text = _patched_text(_disk_text(args.path), args.heading, content, args.mode)
        with open(disk(args.path), "w", encoding="utf-8") as fh:
            fh.write(new_text)
        print(f"seção '{args.heading}' atualizada no disco: {args.path}")


def cmd_ls(args):
    try:
        kwargs = {"limit": args.limit}
        if args.folder:
            kwargs["directory"] = args.folder
        print(mcp("list_vault_files", **kwargs))
    except RuntimeError as exc:
        warn_fallback(exc)
        base = os.path.join(VAULT, args.folder) if args.folder else VAULT
        count = 0
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d != ".obsidian"]
            for name in sorted(files):
                if name.endswith(".md"):
                    rel = os.path.relpath(os.path.join(root, name), VAULT).replace("\\", "/")
                    print(rel)
                    count += 1
                    if count >= args.limit:
                        return


def cmd_outline(args):
    try:
        print(mcp("get_note_outline", path=args.path))
    except RuntimeError as exc:
        warn_fallback(exc)
        with open(disk(args.path), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("#"):
                    print(line.rstrip())


def cmd_links(args):
    try:
        print("== links quebrados ==")
        print(mcp("find_broken_links", limit=args.limit))
        print("\n== notas órfãs ==")
        print(mcp("find_orphaned_notes", limit=args.limit))
    except RuntimeError as exc:
        warn_fallback(exc)
        notes, links = {}, {}
        for root, dirs, files in os.walk(VAULT):
            dirs[:] = [d for d in dirs if d != ".obsidian"]
            for name in files:
                if not name.endswith(".md"):
                    continue
                rel = os.path.relpath(os.path.join(root, name), VAULT).replace("\\", "/")
                notes[name[:-3]] = rel
                with open(os.path.join(root, name), encoding="utf-8", errors="replace") as fh:
                    links[rel] = re.findall(r"\[\[([^\]|#]+)", fh.read())
        print("== links quebrados ==")
        for src, targets in links.items():
            for tgt in targets:
                if tgt.strip() not in notes:
                    print(f"{src} -> [[{tgt.strip()}]]")
        linked = {t.strip() for v in links.values() for t in v}
        print("\n== notas órfãs ==")
        for title, rel in notes.items():
            if title not in linked:
                print(rel)


def cmd_backlinks(args):
    print(mcp("get_backlinks", path=args.path))


def cmd_tags(args):
    print(mcp("list_tags", limit=args.limit))


def cmd_overview(args):
    print(mcp("get_vault_overview"))


def _sync_mcp_config(vault_path):
    """Atualiza o header Authorization de mcp-tools-istefox em mcp_config.json para o vault escolhido.
    Nunca imprime o token."""
    plugin = _vault_plugin_mcp_settings(vault_path)
    if not plugin:
        return False, "plugin mcp-tools-istefox sem token neste vault"
    _urls, token, _src = plugin
    cfg_path = MCP_CONFIG
    if not os.path.isfile(cfg_path):
        return False, f"{cfg_path} não encontrado neste ambiente"
    try:
        with open(cfg_path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError) as exc:
        return False, f"falha ao ler {cfg_path}: {exc}"
    servers = cfg.get("mcpServers")
    if not isinstance(servers, dict):
        return False, f"mcpServers ausente em {cfg_path}"
    target_key = next((k for k in ("mcp-tools-istefox", "obsidian") if isinstance(servers.get(k), dict)), None)
    if not target_key:
        return False, f"servidor mcp-tools-istefox não encontrado em {cfg_path}"
    srv = servers[target_key]
    headers = srv.setdefault("headers", {})
    headers["Authorization"] = token
    tmp_path = cfg_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2)
        fh.write("\n")
    os.replace(tmp_path, cfg_path)
    return True, f"mcp_config.json sincronizado ({target_key} -> broker {BROKER_URL}; efeito na próxima sessão agy)"


def _registered_vault_names():
    names = ["main"] + sorted(k for k in VAULT_CANDIDATES if k != "main")
    return names


def _set_active_mode(target, sync_mcp=False):
    global VAULT_NAME, VAULT, VAULT_MODE, MCP_URL
    low = target.strip().lower()
    valid_names = set(VAULT_CANDIDATES.keys()) | {"auto"}
    if low not in valid_names and not os.path.isdir(os.path.expanduser(target)):
        available = ", ".join(_registered_vault_names() + ["auto"])
        raise SystemExit(f"vault inválido: '{target}' (use {available} ou um caminho existente)")
    os.makedirs(os.path.dirname(ACTIVE_VAULT_FILE), exist_ok=True)
    value = low if low in valid_names else os.path.abspath(os.path.expanduser(target))
    with open(ACTIVE_VAULT_FILE, "w", encoding="utf-8") as fh:
        fh.write(value + "\n")
    VAULT_NAME, VAULT, VAULT_MODE = _resolve_vault(override=value)
    MCP_URL = _mcp_settings()[0][0]
    print(f"vault ativo: {VAULT_NAME} -> {VAULT} (modo: {value})")
    if sync_mcp:
        if value == "auto":
            print("mcp_config.json mantido (modo auto alterna vault.py por diretório; escolha um vault nomeado para fixar o MCP nativo)")
        else:
            ok, msg = _sync_mcp_config(VAULT)
            prefix = "MCP nativo: " if ok else "[aviso] MCP nativo não sincronizado: "
            print(prefix + msg)


def cmd_use(args):
    if not args.target:
        mode = _read_active_mode()
        print(f"modo gravado: {mode} ({ACTIVE_VAULT_FILE})")
        print(f"vault padrão (auto): {DEFAULT_VAULT_NAME}")
        print(f"vault resolvido: {VAULT_NAME} -> {VAULT} ({VAULT_MODE})")
        if os.path.isfile(VAULTS_CONFIG_FILE):
            print(f"config extra: {VAULTS_CONFIG_FILE}")
        for name in _registered_vault_names():
            path = _named_vault_path(name)
            marker = "*" if path and os.path.abspath(path) == os.path.abspath(VAULT) else " "
            exists = "ok" if path and os.path.isdir(path) else "ausente"
            print(f"  {marker} {name}: {path} [{exists}]")
        return
    _set_active_mode(args.target, sync_mcp=args.sync_mcp)


def cmd_toggle(args):
    names = [
        n for n in _registered_vault_names()
        if _named_vault_path(n) and os.path.isdir(_named_vault_path(n))
    ]
    if len(names) < 2:
        current = names[0] if names else VAULT_NAME
        print(f"apenas um vault existente registrado ({current} -> {VAULT}); "
              f"registre vaults adicionais em {VAULTS_CONFIG_FILE} para alternar.")
        return
    idx = names.index(VAULT_NAME) if VAULT_NAME in names else -1
    nxt = names[(idx + 1) % len(names)]
    _set_active_mode(nxt, sync_mcp=args.sync_mcp)


def cmd_status(args):
    urls, _tok, src = _mcp_settings()
    print(f"vault: {VAULT_NAME} -> {VAULT} (modo: {VAULT_MODE})")
    try:
        mcp("get_server_info")
        print(f"MCP ativo em {', '.join(urls)} (token lido de {src})")
    except RuntimeError as exc:
        print(f"MCP indisponível: {exc}")
        print(f"fallback de disco: {VAULT} "
              f"({'existe' if os.path.isdir(VAULT) else 'NÃO EXISTE'})")


def main():
    global VAULT_NAME, VAULT, VAULT_MODE, MCP_URL

    vault_parent = argparse.ArgumentParser(add_help=False)
    vault_parent.add_argument(
        "--vault", dest="vault_override", default=argparse.SUPPRESS,
        help="vault alvo: nome registrado (padrão: main), auto ou caminho",
    )

    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault", dest="vault_override", default=None,
                    help="vault alvo: nome registrado (padrão: main), auto ou caminho")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def io_flags(parser):
        parser.add_argument("--from", dest="from_file")
        parser.add_argument("--stdin", action="store_true")

    def add_sub(name):
        return sub.add_parser(name, parents=[vault_parent])

    p = add_sub("read"); p.add_argument("path"); p.add_argument("--part"); p.set_defaults(fn=cmd_read)
    p = add_sub("search"); p.add_argument("query"); p.add_argument("--limit", type=int, default=20)
    p.add_argument("--semantic", action="store_true"); p.set_defaults(fn=cmd_search)
    p = add_sub("write"); p.add_argument("path"); io_flags(p); p.set_defaults(fn=cmd_write)
    p = add_sub("append"); p.add_argument("path"); io_flags(p); p.set_defaults(fn=cmd_append)
    p = add_sub("patch"); p.add_argument("path"); p.add_argument("--heading", required=True)
    p.add_argument("--mode", default="append", choices=["append", "prepend", "replace"])
    io_flags(p); p.set_defaults(fn=cmd_patch)
    p = add_sub("ls"); p.add_argument("folder", nargs="?"); p.add_argument("--limit", type=int, default=200)
    p.set_defaults(fn=cmd_ls)
    p = add_sub("outline"); p.add_argument("path"); p.set_defaults(fn=cmd_outline)
    p = add_sub("links"); p.add_argument("--limit", type=int, default=100); p.set_defaults(fn=cmd_links)
    p = add_sub("backlinks"); p.add_argument("path"); p.set_defaults(fn=cmd_backlinks)
    p = add_sub("tags"); p.add_argument("--limit", type=int, default=50); p.set_defaults(fn=cmd_tags)
    p = add_sub("overview"); p.set_defaults(fn=cmd_overview)
    p = add_sub("status"); p.set_defaults(fn=cmd_status)
    p = add_sub("use"); p.add_argument("target", nargs="?")
    p.add_argument("--sync-mcp", action="store_true"); p.set_defaults(fn=cmd_use)
    p = add_sub("toggle"); p.add_argument("--sync-mcp", action="store_true"); p.set_defaults(fn=cmd_toggle)

    args = ap.parse_args()
    if getattr(args, "vault_override", None):
        VAULT_NAME, VAULT, VAULT_MODE = _resolve_vault(override=args.vault_override)
        MCP_URL = _mcp_settings()[0][0]
    try:
        args.fn(args)
    except (RuntimeError, WriteNotConfirmed) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
