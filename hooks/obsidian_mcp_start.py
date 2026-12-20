#!/usr/bin/env python3
"""Abre o Obsidian quando o MCP do vault (plugin `mcp-tools-istefox`) não responde.

O servidor MCP mora dentro do Obsidian (plugin "MCP Connector", porta 27200): sem o Obsidian aberto,
o vault fica sem MCP. O hook testa a porta; se estiver fechada, abre o Obsidian desanexado (sobrevive
ao fim da sessão) e espera a porta abrir, até WAIT_SECONDS. Com a porta aberta não faz nada e não
imprime nada.

Eventos (o JSON do evento chega no stdin):
  SessionStart  sempre confere: a sessão só carrega as ferramentas do MCP se o servidor responder ao
                conectar.
  PreToolUse    confere antes de usar o MCP, para a própria sessão religá-lo quando o Obsidian foi
                fechado no meio do caminho: ferramenta `mcp__*` ou comando de shell que roda o
                `vault.py` ou chama o endereço do MCP. Qualquer outra ferramenta sai na hora. Nunca
                bloqueia: se o MCP não subir, a chamada segue e falha (o `vault.py` cai para o disco).

Chamadas em paralelo (várias ferramentas, subagentes, sessões) se revezam numa trava de arquivo, para
não abrir vários Obsidian. Se o Obsidian está aberto mas a porta não abre em WAIT_SECONDS (plugin
desligado, outro vault), o PreToolUse não espera de novo por FAIL_COOLDOWN segundos.

Modo oculto (Linux, padrão quando há `xvfb-run`): o Obsidian abre numa tela virtual do Xvfb, sem
janela, e funciona até sem tela gráfica (sessão SSH). Desliga com OBSIDIAN_MCP_HEADLESS=0; aí o
Obsidian abre com janela e, sem tela gráfica, não abre. O processo oculto leva a marca
OBSIDIAN_MCP_HIDDEN=1 no ambiente.

O Obsidian aceita uma instância só: com a oculta no ar, clicar no ícone só "focaria" a janela
invisível. Por isso o atalho do menu (~/.local/share/applications/md.obsidian.Obsidian.desktop)
chama `--open-visible`, que fecha a instância oculta e abre a normal, que passa a servir o MCP.

Uso: obsidian_mcp_start.py --host claude|antigravity   (JSON do evento no stdin)
  claude       imprime {"systemMessage": ...} só quando abriu o Obsidian ou não conseguiu
  antigravity  imprime {} no SessionStart (ou {"decision": "allow"} no PreToolUse)
     obsidian_mcp_start.py --open-visible [args do Obsidian, ex. obsidian://...]
"""
import argparse
import contextlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlparse

try:
    import fcntl
except ImportError:  # Windows: segue sem a trava
    fcntl = None

DEFAULT_URL = "http://127.0.0.1:27200/mcp"
WAIT_SECONDS = 20
POLL_SECONDS = 0.5
STOP_SECONDS = 10
FAIL_COOLDOWN = 300
HIDDEN_MARKER = "OBSIDIAN_MCP_HIDDEN"
XVFB_SCREEN = "-screen 0 1280x800x24"
VAULT_SCRIPT = "vault.py"


def mcp_address():
    url = urlparse(os.environ.get("OBSIDIAN_MCP_URL") or DEFAULT_URL)
    return url.hostname or "127.0.0.1", url.port or 27200


def port_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def obsidian_running():
    if os.name == "nt" or not shutil.which("pgrep"):
        return False
    return subprocess.run(["pgrep", "-x", "obsidian"], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def launch_command():
    if os.name == "nt":
        exe = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Obsidian", "Obsidian.exe")
        return [exe] if os.path.isfile(exe) else None
    # O `obsidian` do PATH pode ser a CLI oficial (~/.local/bin/obsidian), que só conversa com um Obsidian já
    # aberto e sai sem abrir nada: o app de verdade vem antes.
    for exe in ("/opt/Obsidian/obsidian", "/usr/bin/obsidian", "/snap/bin/obsidian"):
        if os.path.isfile(exe) and os.access(exe, os.X_OK):
            return [exe]
    exe = shutil.which("obsidian")
    if exe and os.path.realpath(exe) != os.path.realpath(os.path.expanduser("~/.local/bin/obsidian")):
        return [exe]
    if shutil.which("flatpak"):
        return ["flatpak", "run", "md.obsidian.Obsidian"]
    return None


def has_display():
    return os.name == "nt" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def headless_wanted():
    """Modo oculto: ligado quando há xvfb-run, salvo OBSIDIAN_MCP_HEADLESS=0/false/no/off."""
    if os.environ.get("OBSIDIAN_MCP_HEADLESS", "").strip().lower() in ("0", "false", "no", "off"):
        return False
    return os.name != "nt" and shutil.which("xvfb-run") is not None


def hidden_launch(cmd):
    """Comando e ambiente para o Obsidian numa tela virtual do Xvfb (X11, mesmo numa sessão Wayland)."""
    env = dict(os.environ)
    for name in ("WAYLAND_DISPLAY", "ELECTRON_OZONE_PLATFORM_HINT"):
        env.pop(name, None)
    env["XDG_SESSION_TYPE"] = "x11"
    env[HIDDEN_MARKER] = "1"
    full = ["xvfb-run", "-a", "-s", XVFB_SCREEN, *cmd, "--ozone-platform=x11", "--disable-gpu"]
    return full, env


def obsidian_pids():
    """PIDs dos processos `obsidian` desta máquina (Linux, via /proc)."""
    pids = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/comm") as fh:
                if fh.read().strip() == "obsidian":
                    pids.append(int(entry))
        except OSError:
            continue
    return pids


def has_marker(pid):
    try:
        with open(f"/proc/{pid}/environ", "rb") as fh:
            return f"{HIDDEN_MARKER}=1".encode() in fh.read().split(b"\0")
    except OSError:
        return False


def parent_pid(pid):
    try:
        with open(f"/proc/{pid}/status") as fh:
            for line in fh:
                if line.startswith("PPid:"):
                    return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return 0


def is_hidden(pid):
    """Oculto = o processo ou um ancestral (o xvfb-run) tem a marca no ambiente. O Electron sobrescreve
    a área do ambiente ao renomear seus processos, então /proc/<pid>/environ do Obsidian vem ilegível."""
    seen = set()
    while pid > 1 and pid not in seen:
        if has_marker(pid):
            return True
        seen.add(pid)
        pid = parent_pid(pid)
    return False


def is_main_process(pid):
    """O processo principal do Electron não tem --type= (zygote, renderer, gpu...) na linha de comando."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            return not any(arg.startswith(b"--type=") for arg in fh.read().split(b"\0"))
    except OSError:
        return False


def hidden_pids():
    if os.name == "nt" or not os.path.isdir("/proc"):
        return []
    return [pid for pid in obsidian_pids() if is_hidden(pid)]


def signal_pids(pids, sig):
    for pid in pids:
        try:
            os.kill(pid, sig)
        except OSError:
            pass


def stop_hidden():
    """Fecha a instância oculta: SIGTERM no processo principal (fecha limpo), SIGKILL no que sobrar."""
    pids = hidden_pids()
    if not pids:
        return False
    signal_pids([pid for pid in pids if is_main_process(pid)] or pids, signal.SIGTERM)
    deadline = time.monotonic() + STOP_SECONDS
    while time.monotonic() < deadline and hidden_pids():
        time.sleep(POLL_SECONDS)
    signal_pids(hidden_pids(), signal.SIGKILL)
    return True


def open_visible(obsidian_args):
    """Atalho do menu: fecha a instância oculta, se houver, e abre o Obsidian com janela."""
    stop_hidden()
    cmd = launch_command()
    if not cmd:
        sys.stderr.write("Obsidian não encontrado nesta máquina.\n")
        return 1
    env = dict(os.environ)
    env.pop(HIDDEN_MARKER, None)
    os.execvpe(cmd[0], cmd + list(obsidian_args), env)


def launch(cmd, env=None):
    """Abre o Obsidian fora do grupo de processos do hook, para o host não matá-lo junto."""
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "close_fds": True, "env": env}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, **kwargs)


def wait_for_port(host, port, deadline):
    while time.monotonic() < deadline:
        if port_open(host, port):
            return True
        time.sleep(POLL_SECONDS)
    return port_open(host, port)


def state_file(kind):
    """Arquivo de estado do usuário (trava, falha recente), em XDG_RUNTIME_DIR ou na pasta temporária."""
    base = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    user = os.getuid() if hasattr(os, "getuid") else os.environ.get("USERNAME", "user")
    return os.path.join(base, f"obsidian-mcp-start-{user}.{kind}")


@contextlib.contextmanager
def launch_lock(deadline):
    """Uma instância por vez entre testar a porta e abrir o Obsidian. Quem espera a trava, ao pegá-la,
    testa a porta de novo. Passado o prazo, ou sem fcntl/arquivo, segue sem a trava."""
    if fcntl is None:
        yield
        return
    try:
        fh = open(state_file("lock"), "a")
    except OSError:
        yield
        return
    with fh:
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    break
                time.sleep(POLL_SECONDS / 2)
        yield


def recently_failed():
    try:
        return time.time() - os.path.getmtime(state_file("failed")) < FAIL_COOLDOWN
    except OSError:
        return False


def record_failure(failed):
    path = state_file("failed")
    try:
        if failed:
            with open(path, "w"):
                pass
        elif os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def ensure_mcp(host, port, at_start):
    """Devolve a mensagem para o usuário, ou None quando não há o que dizer."""
    if port_open(host, port):
        return None
    if not at_start and recently_failed() and obsidian_running():
        return None  # o Obsidian aberto não sobe o MCP: já avisado, não esperar a cada chamada
    started = time.monotonic()
    deadline = started + WAIT_SECONDS
    where = "aberto"
    with launch_lock(deadline):
        if port_open(host, port):
            return None  # outra chamada já subiu o MCP
        if not obsidian_running():
            hidden = headless_wanted()
            if not hidden and not has_display():
                return (f"MCP do Obsidian fora do ar ({host}:{port}) e sem tela gráfica para abrir o "
                        "Obsidian (instale o xvfb para o modo oculto); o vault fica pelo disco.")
            cmd = launch_command()
            if not cmd:
                return (f"MCP do Obsidian fora do ar ({host}:{port}) e o Obsidian não foi encontrado "
                        "nesta máquina; o vault fica pelo disco.")
            env = None
            if hidden:
                cmd, env = hidden_launch(cmd)
                where = "aberto em segundo plano (sem janela)"
            try:
                launch(cmd, env)
            except OSError as exc:
                return f"MCP do Obsidian fora do ar e o Obsidian não abriu ({exc}); o vault fica pelo disco."
        up = wait_for_port(host, port, deadline)
    record_failure(not up)
    if up:
        message = f"Obsidian {where}: MCP do vault no ar em {time.monotonic() - started:.0f}s."
        if at_start:
            message += " Se as ferramentas mcp-tools-istefox não aparecerem, reconecte em /mcp."
        return message
    return (f"Obsidian aberto, mas o MCP não respondeu em {WAIT_SECONDS}s ({host}:{port}): confira "
            "se o plugin MCP Connector está ativo no vault. O vault fica pelo disco.")


def read_event():
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except (OSError, ValueError):
        return {}
    return event if isinstance(event, dict) else {}


def uses_mcp(event, port):
    """PreToolUse: a ferramenta vai usar o MCP? Ferramenta MCP (o matcher já filtrou o servidor) ou
    comando de shell com o vault.py ou com o endereço do MCP (`:27200/mcp`)."""
    tool_call = event.get("toolCall") if isinstance(event.get("toolCall"), dict) else {}
    tool_name = str(event.get("tool_name") or tool_call.get("name") or "")
    if tool_name.startswith("mcp__"):
        return True
    tool_input = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    tool_args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
    command = tool_input.get("command") or tool_args.get("CommandLine")
    return isinstance(command, str) and (VAULT_SCRIPT in command or f":{port}/mcp" in command)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--open-visible":
        return open_visible(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", required=True, choices=("claude", "antigravity"))
    args = parser.parse_args()
    event = read_event()

    host, port = mcp_address()
    message = None
    event_name = event.get("hook_event_name") or event.get("hookEventName") or ""
    at_start = event_name != "PreToolUse"
    if at_start or uses_mcp(event, port):
        message = ensure_mcp(host, port, at_start)
    if args.host == "antigravity":
        payload = {} if at_start else {"decision": "allow"}
        sys.stdout.write(json.dumps(payload))
    elif message:
        sys.stdout.write(json.dumps({"systemMessage": message}, ensure_ascii=False))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
