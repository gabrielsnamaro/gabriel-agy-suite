#!/usr/bin/env python3
"""Varre um repositório (ou pasta) atrás de segredos e dados pessoais, sem nunca imprimir o valor.

Uso:
  scan.py [caminho] [--historico [N]] [--todos] [--json]

  caminho      raiz a varrer (padrão: diretório atual). Se for repositório git, varre os
               arquivos rastreados + os não rastreados que NÃO estão no .gitignore
               (exatamente o que um `git add -A` levaria). Fora de git, varre tudo.
  --historico  também varre as linhas adicionadas nos últimos N commits (padrão 300) de
               todas as branches — um segredo apagado do arquivo continua no histórico.
  --todos      inclui arquivos ignorados pelo .gitignore (ex.: conferir um .env local)
  --json       saída em JSON

Saída: ERRO (segredo/dado pessoal provável), AVISO (suspeito, conferir), código 1 se houver ERRO.
Para aceitar um achado de propósito: comentário `varrer-segredos: ignorar` na mesma linha.
"""
import argparse
import json
import os
import re
import subprocess
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

MAX_BYTES = 2 * 1024 * 1024
SKIP_DIRS = {".git", "node_modules", "vendor", "dist", "build", ".next", ".venv", "__pycache__"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".tgz",
              ".woff", ".woff2", ".ttf", ".mp4", ".mp3", ".ogg", ".xlsx", ".docx", ".pptx", ".db",
              ".sqlite", ".pb", ".jar", ".so", ".exe"}
PLACEHOLDER = re.compile(
    r"(x{4,}|\*{3,}|<[^>]+>|\$\{|process\.env|example|exemplo|changeme|troque|altere|your[_-]?|seu[_-]|sua[_-]|"
    r"dummy|fake|mock|sample|placeholder|redacted|\.\.\.|test|^0+$|"
    r"secret|senha|password|token)", re.I)  # valor que se descreve é nome/placeholder, não segredo
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|fixtures?)/|\.(test|spec)\.[jt]sx?$")
CONFIG_FILE = re.compile(r"(^|/)(\.env[\w.-]*|[\w.-]+\.(env|sh|bash|ini|cfg|conf|properties|toml)|Dockerfile)$")
KNOWN_FAKE_CPF = {"12345678909", "11144477735", "01234567890"}
HEURISTIC_RULES = {"ATRIBUICAO", "ENV_VALOR", "BEARER", "JWT"}


def phrase_like(value):
    """Frase de placeholder (3+ palavras alfabéticas separadas por - _ . ou espaço)."""
    return sum(1 for s in re.split(r"[-_. ]", value) if s.isalpha() and len(s) >= 2) >= 3

# (regra, nível, regex, descrição). O grupo 1, se existir, é o valor a avaliar.
RULES = [
    ("CHAVE_PRIVADA", "ERRO", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"),
     "chave privada PEM"),
    ("CLERK_SECRET", "ERRO", re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{20,}"), "secret key do Clerk/Stripe"),
    ("OPENAI", "ERRO", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}"), "chave da OpenAI"),
    ("GOOGLE_API_KEY", "ERRO", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "API key do Google"),
    ("GOOGLE_OAUTH_SECRET", "ERRO", re.compile(r"\bGOCSPX-[A-Za-z0-9_-]{20,}"), "client secret OAuth do Google"),
    ("AWS_KEY", "ERRO", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "access key AWS"),
    ("GITHUB_TOKEN", "ERRO", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}"),
     "token do GitHub"),
    ("SLACK_TOKEN", "ERRO", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), "token do Slack"),
    ("SENDGRID", "ERRO", re.compile(r"\bSG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{30,}"), "API key do SendGrid"),
    ("DISCORD_WEBHOOK", "ERRO", re.compile(r"https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]{20,}"),
     "URL de webhook do Discord (quem tem a URL posta no canal)"),
    ("PIPEDRIVE_TOKEN", "ERRO", re.compile(r"api_token=([0-9a-f]{40})\b"), "api_token do Pipedrive em URL"),
    ("JWT", "AVISO", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
     "JWT (pode ser token de acesso ou service_role)"),
    ("BEARER", "AVISO", re.compile(r"Bearer\s+([A-Za-z0-9._~+/-]{24,}=*)"), "token Bearer literal"),
    ("ATRIBUICAO", "AVISO", re.compile(
        r"""(?i)\b[\w.-]*(?:secret|token|password|passwd|senha|api[_-]?key|apikey|access[_-]?key|private[_-]?key|client[_-]?secret)[\w.-]*"""
        r"""\s*[:=]\s*["']([^"'\s]{12,})["']"""), "valor literal atribuído a nome de segredo"),
    ("ENV_VALOR", "AVISO", re.compile(
        r"""(?i)^\s*(?:export\s+)?[A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|SENHA|API_KEY|ACCESS_KEY|PRIVATE_KEY)[A-Z0-9_]*\s*=\s*["']?([^"'\s#]{8,})"""),
     "variável de segredo com valor preenchido"),
]
CPF_RE = re.compile(r"(?<![\d.])(\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11})(?![\d.])")
CPF_CONTEXT = re.compile(r"(?i)cpf|documento|taxpayer")
PHONE_RE = re.compile(r"""(?i)(?:telefone|phone|celular|whats\w*|fone)["']?\s*[:=]\s*["']?\+?(55)?\s?\(?\d{2}\)?\s?9?\d{4}[-\s]?\d{4}""")

SENSITIVE_NAMES = [
    (re.compile(r"(^|/)\.env(\.[\w-]+)?$"), "arquivo .env"),
    (re.compile(r"\.(pem|key|p12|pfx|keystore|jks)$"), "chave/certificado"),
    (re.compile(r"(^|/)(credentials|token|google-service-account[\w-]*|service[-_]account[\w-]*)\.json$"), "credencial JSON"),
    (re.compile(r"(^|/)client_secret[\w.-]*\.json$"), "client secret OAuth"),
    (re.compile(r"(^|/)id_(rsa|ed25519|ecdsa)$"), "chave SSH"),
    (re.compile(r"(^|/)cached_header[\w-]*\.txt$"), "cookie de sessão em cache"),
]
ENV_SAFE = re.compile(r"\.env\.(example|sample|template|dist)$")
DATA_EXT = re.compile(r"\.(csv|jsonl|ndjson|tsv|sql|xlsx)$", re.I)


def valid_cpf(raw):
    d = re.sub(r"\D", "", raw)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if (s * 10 % 11) % 10 != int(d[n]):
            return False
    return True


PUBLIC_PREFIX = re.compile(r"^(sk_(?:live|test)_|sk-(?:proj-)?|ghp_|gho_|ghu_|ghs_|ghr_|github_pat_|AIza|GOCSPX-|AKIA|ASIA|"
                           r"SG\.|xox[abprs]-|eyJ|https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/)")


def mask(value):
    """Nunca devolve parte do segredo: só o prefixo público do formato e o tamanho."""
    value = value.strip()
    m = PUBLIC_PREFIX.match(value)
    return (m.group(1) if m else "") + f"…({len(value)} caracteres)"


def git(root, *args):
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def is_repo(root):
    return git(root, "rev-parse", "--is-inside-work-tree").strip() == "true"


def list_files(root, include_ignored):
    if is_repo(root):
        tracked = set(f.replace("\\", "/") for f in filter(None, git(root, "ls-files", "-z").split("\0")))
        untracked = set(f.replace("\\", "/") for f in filter(None, git(root, "ls-files", "-z", "-o", "--exclude-standard").split("\0")))
        files = [(f, f in tracked) for f in sorted(tracked | untracked)]
        if include_ignored:
            ignored = set(f.replace("\\", "/") for f in filter(None, git(root, "ls-files", "-z", "-o", "-i", "--exclude-standard").split("\0")))
            files += [(f, "ignorado") for f in sorted(ignored)
                      if not any(part in SKIP_DIRS for part in f.split("/"))]
        return files
    out = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            rel = os.path.relpath(os.path.join(base, name), root).replace("\\", "/")
            out.append((rel, None))
    return sorted(out)


def scan_text(text, where, findings, line_offset=0):
    in_test = bool(TEST_PATH.search(where))
    is_config = bool(CONFIG_FILE.search(where.split(" @ ")[0]))
    for i, line in enumerate(text.splitlines(), 1):
        if "varrer-segredos: ignorar" in line or len(line) > 5000:
            continue
        for rule, level, rx, desc in RULES:
            for m in rx.finditer(line):
                value = m.group(1) if m.groups() and m.group(1) else m.group(0)
                if rule in HEURISTIC_RULES and in_test:
                    continue  # credencial em teste é falsa por definição; formatos reais (ERRO) seguem valendo
                if rule == "ENV_VALOR" and not is_config:
                    continue  # em código, `pageToken = res.nextPageToken` não é segredo
                if rule in ("ATRIBUICAO", "ENV_VALOR", "BEARER") and (PLACEHOLDER.search(value) or phrase_like(value)):
                    continue
                findings.append({"level": level, "rule": rule, "where": where, "line": i + line_offset,
                                 "msg": f"{desc}: {mask(value)}"})
                break
        if CPF_CONTEXT.search(line) or re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}", line):
            for m in CPF_RE.finditer(line):
                if valid_cpf(m.group(1)) and re.sub(r"\D", "", m.group(1)) not in KNOWN_FAKE_CPF:
                    findings.append({"level": "ERRO", "rule": "CPF", "where": where, "line": i + line_offset,
                                     "msg": "CPF com dígito verificador válido (dado pessoal real?)"})
                    break
        pm = PHONE_RE.search(line)
        if pm and not re.search(r"(\d)\1{4,}|1234|0000", re.sub(r"\D", "", pm.group(0))):
            findings.append({"level": "AVISO", "rule": "TELEFONE", "where": where, "line": i + line_offset,
                             "msg": "telefone literal associado a campo de contato"})


def scan_tree(root, include_ignored, findings):
    for rel, tracked in list_files(root, include_ignored):
        if any(part in SKIP_DIRS for part in rel.split("/")[:-1]):
            continue
        full = os.path.join(root, rel)
        if not os.path.isfile(full) or os.path.islink(full):
            continue
        state = {True: "rastreado pelo git", False: "NÃO rastreado e NÃO ignorado — entraria num `git add -A`",
                 "ignorado": "ignorado pelo .gitignore — não sobe, só existe local", None: "fora de git"}[tracked]
        for rx, desc in SENSITIVE_NAMES:
            if rx.search(rel) and not ENV_SAFE.search(rel):
                level = "ERRO" if tracked in (True, False) else "AVISO"
                findings.append({"level": level, "rule": "ARQUIVO_SENSIVEL", "where": rel, "line": 0,
                                 "msg": f"{desc} ({state})"})
        size = os.path.getsize(full)
        if DATA_EXT.search(rel) and size > 512 * 1024 and tracked in (True, False):
            findings.append({"level": "AVISO", "rule": "DUMP_DE_DADOS", "where": rel, "line": 0,
                             "msg": f"arquivo de dados de {size // 1024} KB ({state}) — possível dump com dado real"})
        if os.path.splitext(rel)[1].lower() in BINARY_EXT or size > MAX_BYTES:
            continue
        try:
            with open(full, "rb") as fh:
                raw = fh.read()
        except OSError:
            continue
        if b"\0" in raw[:4096]:
            continue
        scan_text(raw.decode("utf-8", errors="replace"), rel, findings)


def scan_history(root, limit, findings):
    if not is_repo(root):
        return
    log = git(root, "log", "--all", f"-n{limit}", "-p", "--no-color", "--unified=0",
              "--format=@@COMMIT %h %ad", "--date=short")
    commit, path, lineno = "?", "?", 0
    seen = set()
    for line in log.splitlines():
        if line.startswith("@@COMMIT "):
            commit = line.split(" ", 2)[1] + " (" + line.split(" ", 2)[2] + ")"
            continue
        if line.startswith("+++ b/"):
            path = line[6:]
            continue
        if line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            lineno = int(m.group(1)) - 1 if m else 0
            continue
        if line.startswith("+") and not line.startswith("+++"):
            lineno += 1
            local = []
            scan_text(line[1:], f"{path} @ {commit}", local, lineno - 1)
            for f in local:
                key = (f["rule"], path, f["msg"])
                if key in seen:
                    continue
                seen.add(key)
                f["rule"] = "HISTORICO_" + f["rule"]
                findings.append(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", nargs="?", default=".")
    ap.add_argument("--historico", nargs="?", type=int, const=300, default=None)
    ap.add_argument("--todos", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    root = os.path.abspath(a.path)
    findings = []
    scan_tree(root, a.todos, findings)
    if a.historico:
        scan_history(root, a.historico, findings)
    order = {"ERRO": 0, "AVISO": 1}
    findings.sort(key=lambda f: (order[f["level"]], f["where"], f["line"]))
    if a.json:
        print(json.dumps({"root": root, "findings": findings}, ensure_ascii=False, indent=2))
    else:
        n_err = sum(f["level"] == "ERRO" for f in findings)
        print(f"varrer-segredos — {root}")
        print(f"{n_err} erro(s), {len(findings) - n_err} aviso(s)"
              + (f" | histórico: últimos {a.historico} commits" if a.historico else "") + "\n")
        for f in findings:
            loc = f"{f['where']}:{f['line']}" if f["line"] else f["where"]
            print(f"[{f['level']}] {f['rule']} — {loc}\n    {f['msg']}")
        if not findings:
            print("nenhum achado")
    sys.exit(1 if any(f["level"] == "ERRO" for f in findings) else 0)


if __name__ == "__main__":
    main()
