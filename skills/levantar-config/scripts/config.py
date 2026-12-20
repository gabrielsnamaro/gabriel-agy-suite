#!/usr/bin/env python3
"""Levanta as variáveis de configuração que o código lê e compara com o que está definido.
NUNCA imprime valores: só nomes e se estão presentes/vazios.

Uso:
  config.py [projeto] [--vercel] [--json]

  projeto   raiz do projeto (padrão: diretório atual)
  --vercel  também consulta `npx --no-install vercel env ls` (só nomes e ambientes)
  --json    saída em JSON

Padrões de leitura reconhecidos:
  Node:        process.env.X, process.env['X'], getEnv('X', fallback, required), getNumberEnv(...)
  Vite:        import.meta.env.VITE_X
  Apps Script: _requiredProp('X'), _prop('X'), _numProp('X'), getProperty('X'), ENV.X, ENV['X']
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

SKIP = {"node_modules", ".git", "dist", "build", ".next", "vendor", "coverage", ".vercel"}
SRC_EXT = {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".gs", ".py", ".sh"}
NAME = r"([A-Z][A-Z0-9_]{2,})"
PATTERNS = [
    ("node", re.compile(r"process\.env\." + NAME + r"\b"), None),
    ("node", re.compile(r"process\.env\[\s*['\"]" + NAME + r"['\"]\s*\]"), None),
    ("vite", re.compile(r"import\.meta\.env\." + NAME), None),
    # objeto `env` recebido por parâmetro (ex.: function f(env = process.env) { env.R2_ENDPOINT })
    ("node", re.compile(r"(?<![\w.])env\." + NAME + r"\b"), None),
    ("node", re.compile(r"(?<![\w.])env\[\s*['\"]" + NAME + r"['\"]\s*\]"), None),
    ("getEnv", re.compile(r"\bget(?:Number)?Env\(\s*['\"]" + NAME + r"['\"]([^)]*)\)", re.S), "getenv"),
    # helper próprio do projeto: qualquer função terminada em Env (getPositiveIntegerEnv, requireEnv...)
    ("node", re.compile(r"\b\w*[Ee]nv\(\s*['\"]" + NAME + r"['\"]", re.S), None),
    ("prop", re.compile(r"\b_requiredProp\(\s*['\"]" + NAME + r"['\"]"), "required"),
    ("prop", re.compile(r"\b_(?:num|bool|json)?[Pp]rop\(\s*['\"]" + NAME + r"['\"]"), "optional"),
    ("prop", re.compile(r"\bgetProperty\(\s*['\"]" + NAME + r"['\"]"), None),
    ("prop", re.compile(r"\bENV\." + NAME + r"\b"), None),
    ("prop", re.compile(r"\bENV\[\s*['\"]" + NAME + r"['\"]\s*\]"), None),
    ("python", re.compile(r"os\.(?:environ\.get|getenv)\(\s*['\"]" + NAME + r"['\"]"), None),
    ("python", re.compile(r"os\.environ\[\s*['\"]" + NAME + r"['\"]\s*\]"), None),
]
# Variáveis de ambiente do sistema/plataforma que não são configuração do projeto.
IGNORE = {"NODE_ENV", "HOME", "PATH", "PWD", "USER", "CI", "VERCEL", "VERCEL_ENV", "VERCEL_URL",
          "PORT", "TZ", "LANG", "DEBUG", "SHELL", "TERM", "TMPDIR", "MODE", "DEV", "PROD", "SSR", "BASE_URL"}


def read_env_keys(path):
    """Devolve {nome: 'preenchida'|'vazia'} sem ler o valor para a saída."""
    keys = {}
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
            if m:
                val = m.group(2).strip().strip('"').strip("'")
                keys[m.group(1)] = "preenchida" if val and not val.startswith("#") else "vazia"
    return keys


DYNAMIC = re.compile(r"(?:get(?:Number)?Env|_(?:required|num|bool|json)?[Pp]rop|getProperty|process\.env\[)\(?\s*`([^`]*\$\{[^`]*)`")


def template_regex(tpl):
    parts = re.split(r"\$\{[^}]*\}", tpl)
    return re.compile("^" + "[A-Z0-9_]+".join(re.escape(p) for p in parts) + "$")


def scan_code(root, dyn):
    found = {}
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
        for name in files:
            if os.path.splitext(name)[1] not in SRC_EXT:
                continue
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace("\\", "/")
            try:
                with open(full, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            for m in DYNAMIC.finditer(text):
                tpl = m.group(1)
                dyn.setdefault(tpl, f"{rel}:{text.count(chr(10), 0, m.start()) + 1}")
            for kind, rx, mode in PATTERNS:
                for m in rx.finditer(text):
                    key = m.group(1)
                    if key in IGNORE:
                        continue
                    i = text.count("\n", 0, m.start()) + 1
                    line_end = text.find("\n", m.end())
                    tail = text[m.end():line_end if line_end != -1 else len(text)]
                    required = None
                    if mode == "required":
                        required = True
                    elif mode == "optional":
                        required = False
                    elif mode == "getenv":
                        # getEnv(name, fallback = null, required = true)
                        rest = [a.strip() for a in m.group(2).split(",")] if m.group(2) else []
                        rest = [a for a in rest if a]
                        if len(rest) >= 2 and rest[1] == "false":
                            required = False
                        elif rest and rest[0] not in ("null", "undefined"):
                            required = False
                        else:
                            required = True
                    elif kind in ("node", "vite", "python"):
                        line_start = text.rfind("\n", 0, m.start()) + 1
                        head = text[line_start:m.start()]
                        # tem fallback depois (X || padrão) ou é alternativa de outra (A || X)
                        if re.match(r"\s*(\|\||\?\?)", tail) or re.search(r"(\|\||\?\?)\s*$", head):
                            required = False
                    entry = found.setdefault(key, {"name": key, "kinds": set(), "where": [], "required": None})
                    entry["kinds"].add(kind)
                    if len(entry["where"]) < 3:
                        entry["where"].append(f"{rel}:{i}")
                    if required is True:
                        entry["required"] = True
                    elif required is False and entry["required"] is None:
                        entry["required"] = False
    return found


def vercel_env(root):
    npx_bin = shutil.which("npx") or "npx"
    try:
        out = subprocess.run([npx_bin, "--no-install", "vercel", "env", "ls"], cwd=root,
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=90).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    result = {}
    for line in out.splitlines():
        m = re.match(r"\s*([A-Z][A-Z0-9_]+)\s+(?:Encrypted|Plaintext|Sensitive|Secret)?\s*(.*)$", line)
        if m and m.group(1) not in ("NAME",):
            envs = re.findall(r"\b(Production|Preview|Development)\b", m.group(2))
            if envs:
                result[m.group(1)] = sorted(set(e.lower() for e in envs))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", nargs="?", default=".")
    ap.add_argument("--vercel", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    root = os.path.abspath(a.path)

    dyn = {}
    code = scan_code(root, dyn)
    env_example = read_env_keys(os.path.join(root, ".env.example"))
    env_local = read_env_keys(os.path.join(root, ".env"))
    vercel = vercel_env(root) if a.vercel else None
    is_gas = os.path.isfile(os.path.join(root, ".clasp.json"))

    rows = []
    for key in sorted(code):
        e = code[key]
        is_prop = "prop" in e["kinds"] and not (e["kinds"] - {"prop"})
        row = {
            "name": key,
            "origem": "Script Property" if is_prop else ("Vite (frontend)" if e["kinds"] == {"vite"} else "env"),
            "obrigatoria": {True: "sim", False: "não", None: "?"}[e["required"]],
            "lida_em": e["where"],
            "env_example": None if env_example is None else ("sim" if key in env_example else "NÃO"),
            "env": None if env_local is None else env_local.get(key, "AUSENTE"),
            "vercel": None if vercel is None else (",".join(vercel[key]) if key in vercel else "AUSENTE"),
        }
        if is_prop:
            row["env_example"] = row["env"] = row["vercel"] = None
        rows.append(row)
    dyn_rx = [(template_regex(tpl), where, tpl) for tpl, where in dyn.items()]
    dynamic_hits = {}
    for k in set(env_example or {}) | set(env_local or {}):
        for rx, where, tpl in dyn_rx:
            if k not in code and rx.match(k):
                dynamic_hits[k] = f"{tpl} ({where})"
    unused = sorted(set(env_example or {}) - set(code) - set(dynamic_hits) - IGNORE)

    if a.json:
        print(json.dumps({"root": root, "rows": rows, "env_example_sem_uso": unused}, ensure_ascii=False, indent=2))
        return

    print(f"levantar-config — {root}")
    print(f"{len(rows)} variável(is) lida(s) pelo código"
          + (" | projeto Apps Script: Script Properties não são legíveis daqui (sem clasp run)" if is_gas else "") + "\n")
    hdr = ["NOME", "ORIGEM", "OBRIG.", ".env.example", ".env", "Vercel", "LIDA EM"]
    print(" | ".join(hdr))
    print(" | ".join("---" for _ in hdr))
    for r in rows:
        cells = [r["name"], r["origem"], r["obrigatoria"],
                 r["env_example"] or "—", r["env"] or "—", r["vercel"] or "—", ", ".join(r["lida_em"])]
        print(" | ".join(cells))

    missing_env = [r for r in rows if r["env"] in ("AUSENTE", "vazia") and r["obrigatoria"] != "não"]
    missing_example = [r for r in rows if r["env_example"] == "NÃO"]
    missing_vercel = [r for r in rows if r["vercel"] == "AUSENTE" and r["origem"] != "Vite (frontend)"
                      and r["obrigatoria"] == "sim"]
    unsure_vercel = [r for r in rows if r["vercel"] == "AUSENTE" and r["origem"] != "Vite (frontend)"
                     and r["obrigatoria"] == "?"]
    props = [r for r in rows if r["origem"] == "Script Property"]

    print()
    if missing_env:
        print(f"Faltando ou vazias no .env ({len(missing_env)}) — preencher o valor à mão:")
        for r in missing_env:
            print(f"  {r['name']}=")
    if missing_example:
        print(f"Lidas pelo código mas ausentes do .env.example ({len(missing_example)}):")
        for r in missing_example:
            print(f"  {r['name']}")
    if missing_vercel:
        print(f"Ausentes na Vercel ({len(missing_vercel)}) — comandos (o valor é pedido de forma interativa):")
        for r in missing_vercel:
            print(f"  npx --no-install vercel env add {r['name']} production")
    if dynamic_hits:
        print(f"Lidas por nome dinâmico ({len(dynamic_hits)}) — conferir à mão:")
        for k, src in sorted(dynamic_hits.items()):
            print(f"  {k}  ← {src}")
    if unsure_vercel:
        print(f"Ausentes na Vercel com obrigatoriedade incerta ({len(unsure_vercel)}) — ler o código antes de criar "
              "(pode ser alternativa de outra variável):")
        for r in unsure_vercel:
            print(f"  {r['name']}  ← {', '.join(r['lida_em'])}")
    if unused:
        print(f"No .env.example mas não lidas pelo código ({len(unused)}) — possivelmente obsoletas:")
        for k in unused:
            print(f"  {k}")
    if props:
        req = [r["name"] for r in props if r["obrigatoria"] == "sim"]
        print(f"Script Properties lidas ({len(props)}; obrigatórias: {len(req)}). Conferir no editor do Apps Script:")
        print("  Configurações do projeto → Propriedades do script")
        for r in props:
            print(f"  {r['name']}{'  (obrigatória — exceção se faltar)' if r['obrigatoria'] == 'sim' else ''}")


if __name__ == "__main__":
    main()
