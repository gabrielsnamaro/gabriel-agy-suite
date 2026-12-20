#!/usr/bin/env python3
"""Script CLI para triagem, padronização ISO e envio de mídias de progresso pessoal.

Varre a Área de Trabalho (e opcionalmente Downloads) ou a pasta `_Inbox` no Google Drive,
padroniza nomes no formato ISO (`AAAA-MM-DD - ...`) e envia arquivos verificados por
tamanho exato em bytes para o Google Drive (`Progresso_e_Evolucao/`), com fallback local
via `--local` / `--dest`.

Uso:
  python triagem.py --init-drive
  python triagem.py --scan
  python triagem.py --scan --include-downloads
  python triagem.py --scan-inbox
  python triagem.py --file "video.mp4" --category piano --artist "Beethoven" --title "Moonlight Sonata" --detail "3rd Movement" --dry-run
  python triagem.py --file "video.mp4" --category piano --artist "Beethoven" --title "Moonlight Sonata" --keep-local
  python triagem.py --inbox-file "VID_20261128.mp4" --category guitarra --artist "Lamb of God" --title "11th Hour" --dry-run
  python triagem.py --migrate-local "~/Documents/Progresso_e_Evolucao" --dry-run
"""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple

if sys.platform == "win32":
    import winreg
else:
    winreg = None

# Configuração de encoding UTF-8 seguro para Windows
for _stream in (sys.stdout, sys.stderr, sys.stdin):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_ROOT_FOLDER_NAME = "Progresso_e_Evolucao"
DEFAULT_INBOX_FOLDER_NAME = "_Inbox"
FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
UPLOAD_TIMEOUT_SECONDS = 1800

CANONICAL_FOLDERS: Tuple[str, ...] = (
    "Musica/Piano/Gravacoes",
    "Musica/Guitarra/Gravacoes",
    "Academia/Videos_Execucao",
    "Academia/Fotos_Evolucao",
)

# Mapeamento canônico de categorias para subpastas de destino
CATEGORY_MAPPING: Dict[str, str] = {
    "piano": "Musica/Piano/Gravacoes",
    "guitarra": "Musica/Guitarra/Gravacoes",
    "academia-video": "Academia/Videos_Execucao",
    "academia-execucao": "Academia/Videos_Execucao",  # Alias semântico
    "academia-foto": "Academia/Fotos_Evolucao",
    "academia-evolucao": "Academia/Fotos_Evolucao",  # Alias semântico
}

VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | IMAGE_EXTENSIONS


def _read_windows_shell_folder(value_name: str) -> Optional[Path]:
    """Lê um caminho de pasta do usuário no Registro do Windows, se disponível."""
    if sys.platform != "win32" or winreg is None:
        return None

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            raw_value, _ = winreg.QueryValueEx(key, value_name)
    except OSError:
        return None

    if not isinstance(raw_value, str) or not raw_value.strip():
        return None

    expanded = os.path.expandvars(raw_value.strip())
    candidate = Path(expanded).expanduser()
    try:
        if candidate.is_dir():
            return candidate.resolve()
    except OSError:
        return None
    return None


def detect_desktop_dir(source_override: Optional[str] = None) -> Path:
    """Localiza a Área de Trabalho ativa do usuário, priorizando fora do OneDrive legado."""
    if source_override:
        p = Path(source_override).expanduser().resolve()
        if not p.is_dir():
            raise FileNotFoundError(f"Diretório de origem não encontrado: {p}")
        return p

    win_desktop = _read_windows_shell_folder("Desktop")
    if win_desktop is not None:
        return win_desktop

    home = Path.home()
    candidates = [
        home / "Desktop",
        home / "OneDrive" / "Área de Trabalho",
        home / "OneDrive" / "Desktop",
    ]

    for candidate in candidates:
        try:
            if candidate.is_dir():
                return candidate.resolve()
        except OSError:
            continue

    return (home / "Desktop").resolve()


def detect_downloads_dir() -> Path:
    """Localiza a pasta Downloads ativa do usuário."""
    win_downloads = _read_windows_shell_folder("{374DE290-123F-4565-9164-39C4925E467B}")
    if win_downloads is not None:
        return win_downloads

    return (Path.home() / "Downloads").resolve()


def detect_base_dest_dir(dest_override: Optional[str] = None) -> Path:
    """Identifica o diretório base local para fallback (--local / --dest)."""
    if dest_override:
        return Path(dest_override).expanduser().resolve()

    env_dir = os.environ.get("PROGRESSO_BASE_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()

    return (Path.home() / "Documents" / "Progresso_e_Evolucao").resolve()


def get_config_path(config_override: Optional[str] = None) -> Path:
    """Resolve o caminho do arquivo de configuração local fora do Git."""
    if config_override:
        return Path(config_override).expanduser().resolve()

    env_path = os.environ.get("PROGRESSO_CONFIG_PATH")
    if env_path:
        return Path(env_path).expanduser().resolve()

    return (Path.home() / ".gemini" / "config" / "registrar-progresso.json").resolve()


def load_drive_config(config_path: Path) -> Dict[str, Any]:
    """Carrega e valida a configuração do Google Drive sem silenciar ausências."""
    if not config_path.is_file():
        raise FileNotFoundError(
            f"Configuração do Google Drive não encontrada em '{config_path}'. "
            "Execute primeiro: python triagem.py --init-drive"
        )

    with config_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    if not isinstance(data, dict):
        raise ValueError(f"Arquivo de configuração inválido em '{config_path}': esperado objeto JSON.")

    required_keys = ("account", "root_folder_id", "inbox_folder_id", "folders")
    missing = [key for key in required_keys if not data.get(key)]
    if missing:
        raise ValueError(
            f"Configuração incompleta em '{config_path}' (campos ausentes: {', '.join(missing)}). "
            "Execute: python triagem.py --init-drive"
        )

    folders = data["folders"]
    if not isinstance(folders, dict):
        raise ValueError(f"Campo 'folders' inválido em '{config_path}'.")

    for rel_path in CANONICAL_FOLDERS:
        entry = folders.get(rel_path)
        if not isinstance(entry, dict) or not entry.get("id"):
            raise ValueError(
                f"Subpasta canônica '{rel_path}' ausente ou sem ID em '{config_path}'. "
                "Execute: python triagem.py --init-drive"
            )

    data.setdefault("root_folder_name", DEFAULT_ROOT_FOLDER_NAME)
    data.setdefault("root_folder_url", drive_folder_url(str(data["root_folder_id"])))
    data.setdefault("inbox_folder_name", DEFAULT_INBOX_FOLDER_NAME)
    data.setdefault("inbox_folder_url", drive_folder_url(str(data["inbox_folder_id"])))

    return data


def save_drive_config(config_path: Path, config_data: Dict[str, Any]) -> None:
    """Grava a configuração local do Google Drive em UTF-8."""
    config_path.parent.mkdir(parents=True, exist_ok=True)
    with config_path.open("w", encoding="utf-8") as fh:
        json.dump(config_data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def resolve_gdrive_executable() -> str:
    """Localiza o executável da CLI `gdrive` no PATH da sessão."""
    exe = shutil.which("gdrive")
    if not exe:
        raise RuntimeError(
            "CLI 'gdrive' não encontrada no PATH. A CLI 'gdrive' precisa estar disponível na sessão Antigravity."
        )
    return exe


def run_gdrive(args: List[str], account: str, timeout: int = 120) -> Tuple[str, str]:
    """Executa a CLI `gdrive` com `AGY_ACCOUNT` fixado e sem shell=True."""
    exe = resolve_gdrive_executable()
    env = os.environ.copy()
    env["AGY_ACCOUNT"] = account

    proc = subprocess.run(
        [exe, *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        details = proc.stderr.strip() or proc.stdout.strip() or f"exit code {proc.returncode}"
        raise RuntimeError(f"Falha ao executar gdrive ({' '.join(args)}): {details}")

    return proc.stdout, proc.stderr


def _parse_gdrive_json(raw_stdout: str, strict: bool = True) -> Any:
    """Interpreta stdout JSON da CLI `gdrive`, tolerando saída vazia ou `null`."""
    text = (raw_stdout or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        if strict:
            raise
        return None


def drive_folder_url(folder_id: str) -> str:
    """Retorna a URL web canônica de uma pasta no Google Drive."""
    return f"https://drive.google.com/drive/folders/{folder_id}"


def drive_file_url(info: Dict[str, Any], file_id: str) -> str:
    """Retorna a URL web canônica de um arquivo no Google Drive."""
    return info.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}/view"


def drive_ls(folder_id: Optional[str], account: str) -> List[Dict[str, Any]]:
    """Lista itens de uma pasta no Drive normalizando os formatos de retorno da CLI."""
    cmd = ["readonly", "ls", folder_id or "root", "--json"]

    stdout, _ = run_gdrive(cmd, account=account)
    parsed = _parse_gdrive_json(stdout)
    if parsed is None:
        return []
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    if isinstance(parsed, dict):
        for key in ("files", "items"):
            nested = parsed.get(key)
            if isinstance(nested, list):
                return [item for item in nested if isinstance(item, dict)]
        return []
    raise RuntimeError(f"Formato inesperado em `gdrive readonly ls --json`: {type(parsed).__name__}")


def drive_info(file_id: str, account: str) -> Dict[str, Any]:
    """Consulta metadados completos de um arquivo ou pasta no Drive."""
    stdout, _ = run_gdrive(["readonly", "info", file_id, "--json"], account=account)
    parsed = _parse_gdrive_json(stdout)
    if not isinstance(parsed, dict) or not parsed.get("id"):
        raise RuntimeError(f"Resposta inválida em `gdrive readonly info {file_id} --json`.")
    return parsed


def ensure_drive_folder(name: str, parent_id: Optional[str], account: str) -> str:
    """Garante a existência de uma pasta no Drive de forma idempotente."""
    existing = drive_ls(parent_id, account=account)
    for item in existing:
        if item.get("mimeType") == FOLDER_MIME_TYPE and item.get("name") == name and item.get("id"):
            return str(item["id"])

    cmd = ["mutate", "mkdir", name]
    if parent_id:
        cmd.extend(["--parent", parent_id])
    cmd.append("--json")

    stdout, _ = run_gdrive(cmd, account=account)
    parsed = _parse_gdrive_json(stdout, strict=False)
    if isinstance(parsed, dict) and parsed.get("id"):
        return str(parsed["id"])

    # `gdrive mutate mkdir --json` pode retornar stdout vazio ou texto não-JSON mesmo após criar a pasta.
    refreshed = drive_ls(parent_id, account=account)
    for item in refreshed:
        if item.get("mimeType") == FOLDER_MIME_TYPE and item.get("name") == name and item.get("id"):
            return str(item["id"])

    raise RuntimeError(f"Não foi possível obter o ID da pasta '{name}' após criação no Drive.")


def init_drive_structure(config_path: Path, account: str) -> Dict[str, Any]:
    """Cria/reaproveita a árvore canônica no Google Drive e grava a configuração local."""
    root_id = ensure_drive_folder(DEFAULT_ROOT_FOLDER_NAME, None, account=account)
    inbox_id = ensure_drive_folder(DEFAULT_INBOX_FOLDER_NAME, root_id, account=account)

    # Cache por (parent_id, segment) para evitar listagens repetidas em pastas intermediárias.
    segment_cache: Dict[Tuple[str, str], str] = {}
    folders_map: Dict[str, Dict[str, str]] = {}

    for rel_path in CANONICAL_FOLDERS:
        current_parent = root_id
        for segment in rel_path.split("/"):
            cache_key = (current_parent, segment)
            if cache_key not in segment_cache:
                segment_cache[cache_key] = ensure_drive_folder(segment, current_parent, account=account)
            current_parent = segment_cache[cache_key]

        folders_map[rel_path] = {
            "id": current_parent,
            "url": drive_folder_url(current_parent),
        }

    config_data: Dict[str, Any] = {
        "account": account,
        "root_folder_name": DEFAULT_ROOT_FOLDER_NAME,
        "root_folder_id": root_id,
        "root_folder_url": drive_folder_url(root_id),
        "inbox_folder_name": DEFAULT_INBOX_FOLDER_NAME,
        "inbox_folder_id": inbox_id,
        "inbox_folder_url": drive_folder_url(inbox_id),
        "folders": folders_map,
    }
    save_drive_config(config_path, config_data)
    return config_data


def verify_uploaded_file(
    file_id: str,
    expected_name: str,
    expected_parent_id: str,
    expected_size_bytes: int,
    account: str,
) -> Dict[str, Any]:
    """Confirma nome, pasta pai e tamanho exato em bytes de um arquivo enviado ao Drive."""
    info = drive_info(file_id, account=account)

    actual_name = info.get("name")
    if actual_name != expected_name:
        raise RuntimeError(
            f"Verificação pós-upload falhou para {file_id}: nome esperado '{expected_name}', obtido '{actual_name}'."
        )

    parents = info.get("parents") or []
    if expected_parent_id not in parents:
        raise RuntimeError(
            f"Verificação pós-upload falhou para {file_id}: pasta pai '{expected_parent_id}' ausente em {parents}."
        )

    raw_size = info.get("size")
    try:
        actual_size = int(raw_size)
    except (TypeError, ValueError):
        raise RuntimeError(
            f"Verificação pós-upload falhou para {file_id}: tamanho inválido no Drive ({raw_size!r})."
        )

    if actual_size != expected_size_bytes:
        raise RuntimeError(
            f"Verificação pós-upload falhou para {file_id}: esperado {expected_size_bytes} bytes, obtido {actual_size} bytes."
        )

    return info


def upload_file_to_drive(filepath: Path, parent_id: str, account: str) -> Dict[str, Any]:
    """Faz upload de um arquivo local para o Drive e valida integridade via `readonly info`."""
    expected_size = filepath.stat().st_size
    expected_name = filepath.name

    stdout, _ = run_gdrive(
        ["mutate", "upload", str(filepath), "--parent", parent_id, "--json"],
        account=account,
        timeout=UPLOAD_TIMEOUT_SECONDS,
    )

    file_id: Optional[str] = None
    parsed = _parse_gdrive_json(stdout, strict=False)
    if isinstance(parsed, dict) and parsed.get("id"):
        file_id = str(parsed["id"])

    if not file_id:
        # `gdrive mutate upload --json` pode retornar stdout vazio ou texto não-JSON; recupera o ID via listagem.
        items = drive_ls(parent_id, account=account)
        matches = [
            item
            for item in items
            if item.get("mimeType") != FOLDER_MIME_TYPE
            and item.get("name") == expected_name
            and item.get("id")
        ]
        if len(matches) == 1:
            file_id = str(matches[0]["id"])
        elif len(matches) > 1:
            size_matches = [m for m in matches if str(m.get("size")) == str(expected_size)]
            if len(size_matches) == 1:
                file_id = str(size_matches[0]["id"])
            else:
                raise RuntimeError(
                    f"Múltiplos arquivos '{expected_name}' encontrados na pasta {parent_id} após upload."
                )

    if not file_id:
        raise RuntimeError(
            f"Upload de '{expected_name}' não retornou ID e o arquivo não foi localizado em {parent_id}."
        )

    return verify_uploaded_file(
        file_id=file_id,
        expected_name=expected_name,
        expected_parent_id=parent_id,
        expected_size_bytes=expected_size,
        account=account,
    )


def infer_category(filename: str) -> Optional[str]:
    """Infere a categoria temática com base em palavras-chave e extensão do arquivo."""
    name_lower = filename.lower()
    ext = Path(filename).suffix.lower()

    piano_keywords = [
        "piano", "teclado", "keyboard", "sonata", "valse", "waltz",
        "chopin", "beethoven", "bach", "mozart", "satie", "nocturne", "ameli",
    ]
    guitar_keywords = [
        "guitar", "guitarra", "violao", "riff", "solo", "nevermore",
        "theater", "repentance", "pink floyd", "comfortably numb",
    ]
    gym_video_keywords = [
        "academia", "treino", "execucao", "agachamento", "supino", "terra",
        "remada", "legpress", "rosca", "desenvolvimento", "elevacao", "gym",
    ]
    gym_photo_keywords = [
        "foto", "shape", "evolucao", "frontal", "lateral", "traseira",
        "costas", "fisico", "peso",
    ]

    if any(k in name_lower for k in piano_keywords):
        return "piano"
    if any(k in name_lower for k in guitar_keywords):
        return "guitarra"
    if any(k in name_lower for k in gym_photo_keywords):
        return "academia-foto"
    if any(k in name_lower for k in gym_video_keywords):
        return "academia-video"

    # Inferência por tipo de mídia quando não há termos nos nomes
    if ext in IMAGE_EXTENSIONS:
        return "academia-foto"

    return None


def format_file_size(size_bytes: int) -> str:
    """Retorna tamanho de arquivo formatado com unidade apropriada."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    if size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def validate_iso_date(date_str: str) -> str:
    """Valida se a string fornecida obedece ao padrão ISO AAAA-MM-DD."""
    date_clean = date_str.strip()
    try:
        datetime.strptime(date_clean, "%Y-%m-%d")
        return date_clean
    except ValueError:
        raise ValueError(f"Data inválida: '{date_str}'. Formato obrigatório: AAAA-MM-DD.")


def build_target_filename(
    category: str,
    ext: str,
    date_str: str,
    artist: Optional[str] = None,
    title: Optional[str] = None,
    detail: Optional[str] = None,
    gym_type: Optional[str] = None,
    original_stem: str = "",
) -> str:
    """Gera o nome de arquivo canônico ISO de acordo com a categoria e metadados."""
    ext_norm = ext.lower() if ext.startswith(".") else f".{ext.lower()}"

    if category in ("piano", "guitarra"):
        # Padrão Música: AAAA-MM-DD - [Artista] - [Nome da Música] (Detalhe opcional).[ext]
        parts = [date_str]
        if artist and artist.strip():
            parts.append(artist.strip())
        if title and title.strip():
            parts.append(title.strip())
        elif not (artist and artist.strip()):
            parts.append(original_stem.strip() or "Gravacao")

        base_name = " - ".join(parts)
        if detail and detail.strip():
            base_name += f" ({detail.strip()})"

        return f"{base_name}{ext_norm}"

    if category in ("academia-video", "academia-execucao", "academia-foto", "academia-evolucao"):
        # Padrão Academia: AAAA-MM-DD - Academia - [Tipo] (Exercício ou Detalhe).[ext]
        if gym_type and gym_type.strip():
            gym_kind = gym_type.strip()
        else:
            gym_kind = "Execucao" if category in ("academia-video", "academia-execucao") else "Foto"

        paren_parts = []
        if title and title.strip():
            paren_parts.append(title.strip())
        if detail and detail.strip():
            paren_parts.append(detail.strip())

        if paren_parts:
            inside_paren = " - ".join(paren_parts)
            base_name = f"{date_str} - Academia - {gym_kind} ({inside_paren})"
        else:
            base_name = f"{date_str} - Academia - {gym_kind}"

        return f"{base_name}{ext_norm}"

    raise ValueError(f"Categoria desconhecida para nomenclatura: '{category}'")


def scan_media(source_dir: Path) -> List[Dict[str, Any]]:
    """Varre o diretório em busca de mídias de imagem e vídeo pendentes de triagem."""
    results: List[Dict[str, Any]] = []

    if not source_dir.is_dir():
        return results

    try:
        entries = sorted(source_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError as err:
        sys.stderr.write(f"Erro ao acessar diretório {source_dir}: {err}\n")
        return results

    resolved_source = str(source_dir.resolve())
    for item in entries:
        if not item.is_file():
            continue

        ext = item.suffix.lower()
        if ext not in MEDIA_EXTENSIONS:
            continue

        try:
            stat = item.stat()
            mtime = datetime.fromtimestamp(stat.st_mtime)
            inferred = infer_category(item.name)

            results.append({
                "name": item.name,
                "path": str(item.resolve()),
                "source_dir": resolved_source,
                "extension": ext,
                "size_bytes": stat.st_size,
                "size_formatted": format_file_size(stat.st_size),
                "date": mtime.strftime("%Y-%m-%d"),
                "datetime": mtime.strftime("%Y-%m-%d %H:%M:%S"),
                "inferred_category": inferred or "indefinido",
                "status": "Pendente",
                "_mtime": stat.st_mtime,
            })
        except OSError:
            continue

    return results


def scan_local_sources(source_dirs: List[Path]) -> List[Dict[str, Any]]:
    """Varre uma ou mais pastas locais, mesclando e ordenando por mtime descendente."""
    seen_dirs: set[Path] = set()
    combined: List[Dict[str, Any]] = []

    for directory in source_dirs:
        resolved = directory.resolve()
        if resolved in seen_dirs:
            continue
        seen_dirs.add(resolved)
        combined.extend(scan_media(resolved))

    combined.sort(key=lambda item: item.get("_mtime", 0.0), reverse=True)
    for item in combined:
        item.pop("_mtime", None)
    return combined


def scan_drive_inbox(config: Dict[str, Any], account: str) -> List[Dict[str, Any]]:
    """Lista mídias pendentes na pasta `_Inbox` do Google Drive."""
    inbox_id = config["inbox_folder_id"]
    items = drive_ls(inbox_id, account=account)
    results: List[Dict[str, Any]] = []

    for item in items:
        if item.get("mimeType") == FOLDER_MIME_TYPE:
            continue

        name = str(item.get("name") or "")
        ext = Path(name).suffix.lower()
        if ext not in MEDIA_EXTENSIONS:
            continue

        file_id = str(item.get("id") or "")
        if not file_id:
            continue

        raw_size = item.get("size")
        try:
            size_bytes = int(raw_size) if raw_size is not None else 0
        except (TypeError, ValueError):
            size_bytes = 0

        modified_raw = str(item.get("modifiedTime") or "")
        date_part = modified_raw[:10] if len(modified_raw) >= 10 else ""
        dt_part = modified_raw[:19].replace("T", " ") if len(modified_raw) >= 19 else modified_raw

        results.append({
            "id": file_id,
            "name": name,
            "extension": ext,
            "size_bytes": size_bytes,
            "size_formatted": format_file_size(size_bytes),
            "date": date_part,
            "datetime": dt_part,
            "inferred_category": infer_category(name) or "indefinido",
            "web_url": drive_file_url(item, file_id),
            "status": "Pendente (Drive _Inbox)",
            "_modified": modified_raw,
        })

    results.sort(key=lambda entry: entry.get("_modified", ""), reverse=True)
    for entry in results:
        entry.pop("_modified", None)
    return results


def print_scan_table(files: List[Dict[str, Any]], source_dirs: List[Path]) -> None:
    """Exibe em terminal uma tabela legível das mídias identificadas na varredura local."""
    dirs_label = ", ".join(str(d) for d in source_dirs)
    header_title = f"Varredura de Mídias de Progresso: {dirs_label}"
    sep = "=" * 96
    sub_sep = "-" * 96

    print(sep)
    print(header_title)
    print(sep)

    if not files:
        print("Nenhum arquivo de mídia (.mp4, .mov, .jpg, .png...) encontrado na pasta.")
        print("Diretório limpo e organizado!\n")
        return

    print(f"{'Data Modificação':<20} {'Tamanho':<10} {'Categoria Inferida':<22} {'Status':<10} {'Arquivo'}")
    print(sub_sep)
    for f in files:
        dt = f["datetime"]
        sz = f["size_formatted"]
        cat = f["inferred_category"]
        st = f["status"]
        nm = f["name"]
        print(f"{dt:<20} {sz:<10} {cat:<22} {st:<10} {nm}")
    print(sub_sep)
    print(f"Total de arquivos pendentes encontrados: {len(files)}\n")


def print_inbox_table(files: List[Dict[str, Any]], config: Dict[str, Any]) -> None:
    """Exibe em terminal uma tabela legível das mídias na pasta `_Inbox` do Drive."""
    sep = "=" * 108
    sub_sep = "-" * 108

    print(sep)
    print(
        f"Varredura Drive _Inbox ({config['account']}): "
        f"{config['inbox_folder_name']} [{config['inbox_folder_id']}]"
    )
    print(f"URL: {config['inbox_folder_url']}")
    print(sep)

    if not files:
        print("Nenhum arquivo de mídia pendente encontrado em Drive _Inbox.\n")
        return

    print(f"{'Data Modificação':<20} {'Tamanho':<10} {'Categoria Inferida':<20} {'ID':<34} {'Arquivo'}")
    print(sub_sep)
    for f in files:
        print(
            f"{f['datetime']:<20} {f['size_formatted']:<10} "
            f"{f['inferred_category']:<20} {f['id']:<34} {f['name']}"
        )
    print(sub_sep)
    print(f"Total de arquivos pendentes no _Inbox: {len(files)}\n")


def resolve_source_file(
    file_arg: str,
    source_dir: Path,
    extra_dirs: Optional[List[Path]] = None,
) -> Path:
    """Resolve o caminho absoluto do arquivo a processar."""
    candidate = Path(file_arg).expanduser()
    if candidate.is_file():
        return candidate.resolve()

    search_dirs = [source_dir]
    if extra_dirs:
        search_dirs.extend(extra_dirs)

    checked = [str(candidate)]
    for directory in search_dirs:
        in_dir = directory / file_arg
        checked.append(str(in_dir))
        if in_dir.is_file():
            return in_dir.resolve()

    raise FileNotFoundError(
        f"Arquivo não encontrado: '{file_arg}'. Verificado em: {', '.join(checked)}."
    )


def _resolve_category(category_arg: Optional[str], filename: str) -> str:
    """Valida a categoria informada ou tenta inferi-la pelo nome do arquivo."""
    if category_arg:
        category_key = category_arg.lower().strip()
        if category_key not in CATEGORY_MAPPING:
            valid_cats = ", ".join(sorted(set(CATEGORY_MAPPING.keys())))
            raise ValueError(
                f"Categoria inválida: '{category_arg}'. Categorias aceitas: {valid_cats}."
            )
        return category_key

    inferred = infer_category(filename)
    if inferred:
        return inferred

    raise ValueError(
        f"Categoria não informada e não identificada automaticamente para '{filename}'. "
        "Use --category (piano, guitarra, academia-video, academia-foto)."
    )


def process_file_local_action(
    source_file: Path,
    category: str,
    base_dest_dir: Path,
    date_str: Optional[str] = None,
    artist: Optional[str] = None,
    title: Optional[str] = None,
    detail: Optional[str] = None,
    gym_type: Optional[str] = None,
    is_dry_run: bool = False,
) -> Dict[str, Any]:
    """Calcula o destino canônico local e move (ou simula a movimentação) do arquivo."""
    category_key = _resolve_category(category, source_file.name)
    sub_dir = CATEGORY_MAPPING[category_key]
    target_dir = base_dest_dir / sub_dir

    if date_str:
        final_date = validate_iso_date(date_str)
    else:
        mtime = datetime.fromtimestamp(source_file.stat().st_mtime)
        final_date = mtime.strftime("%Y-%m-%d")

    target_filename = build_target_filename(
        category=category_key,
        ext=source_file.suffix,
        date_str=final_date,
        artist=artist,
        title=title,
        detail=detail,
        gym_type=gym_type,
        original_stem=source_file.stem,
    )

    target_file = target_dir / target_filename
    dest_exists = target_file.exists() and target_file.resolve() != source_file.resolve()

    result_info: Dict[str, Any] = {
        "success": True,
        "action": "dry-run" if is_dry_run else "move",
        "backend": "local",
        "category": category_key,
        "sub_dir": sub_dir,
        "source": str(source_file),
        "destination": str(target_file),
        "target_filename": target_filename,
        "destination_exists": dest_exists,
        "file_url": target_file.as_uri(),
    }

    if is_dry_run:
        return result_info

    if dest_exists:
        raise FileExistsError(
            f"O arquivo de destino já existe: '{target_file}'. "
            "Operação cancelada para evitar sobrescrita acidental de progresso."
        )

    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source_file), str(target_file))
    return result_info


def process_file_drive_action(
    source_file: Path,
    category: str,
    config: Dict[str, Any],
    account: str,
    date_str: Optional[str] = None,
    artist: Optional[str] = None,
    title: Optional[str] = None,
    detail: Optional[str] = None,
    gym_type: Optional[str] = None,
    is_dry_run: bool = False,
    keep_local: bool = False,
) -> Dict[str, Any]:
    """Renomeia via staging, envia ao Google Drive, verifica bytes e remove local se aplicável."""
    category_key = _resolve_category(category, source_file.name)
    sub_dir = CATEGORY_MAPPING[category_key]
    folder_entry = config["folders"][sub_dir]
    target_folder_id = str(folder_entry["id"])
    target_folder_url = str(folder_entry.get("url") or drive_folder_url(target_folder_id))

    stat = source_file.stat()
    local_size = stat.st_size
    if date_str:
        final_date = validate_iso_date(date_str)
    else:
        final_date = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d")

    target_filename = build_target_filename(
        category=category_key,
        ext=source_file.suffix,
        date_str=final_date,
        artist=artist,
        title=title,
        detail=detail,
        gym_type=gym_type,
        original_stem=source_file.stem,
    )

    remote_items = drive_ls(target_folder_id, account=account)
    dest_exists = any(
        item.get("mimeType") != FOLDER_MIME_TYPE and item.get("name") == target_filename
        for item in remote_items
    )

    result_info: Dict[str, Any] = {
        "success": True,
        "action": "dry-run" if is_dry_run else "upload",
        "backend": "gdrive",
        "account": account,
        "category": category_key,
        "sub_dir": sub_dir,
        "source": str(source_file),
        "destination": f"gdrive://{account}/{config['root_folder_name']}/{sub_dir}/{target_filename}",
        "target_folder_id": target_folder_id,
        "target_folder_url": target_folder_url,
        "target_filename": target_filename,
        "destination_exists": dest_exists,
        "size_bytes": local_size,
        "size_formatted": format_file_size(local_size),
        "keep_local": keep_local,
        "local_deleted": False,
        "verified": False,
    }

    if is_dry_run:
        return result_info

    if dest_exists:
        raise FileExistsError(
            f"O arquivo '{target_filename}' já existe no Drive em '{sub_dir}' ({target_folder_id}). "
            "Operação cancelada para evitar duplicação acidental."
        )

    # `gdrive mutate upload` não tem flag --name; fazemos staging com o nome ISO exato.
    with tempfile.TemporaryDirectory(prefix="triagem_stage_") as tmpdir:
        staged_path = Path(tmpdir) / target_filename
        try:
            os.link(source_file, staged_path)
        except OSError:
            shutil.copy2(source_file, staged_path)

        info = upload_file_to_drive(staged_path, parent_id=target_folder_id, account=account)

    file_id = str(info["id"])
    result_info["file_id"] = file_id
    result_info["file_url"] = drive_file_url(info, file_id)
    result_info["verified"] = True

    if not keep_local:
        source_file.unlink()
        result_info["local_deleted"] = True

    return result_info


def process_inbox_file_action(
    inbox_file_arg: str,
    config: Dict[str, Any],
    account: str,
    category: Optional[str] = None,
    date_str: Optional[str] = None,
    artist: Optional[str] = None,
    title: Optional[str] = None,
    detail: Optional[str] = None,
    gym_type: Optional[str] = None,
    is_dry_run: bool = False,
) -> Dict[str, Any]:
    """Renomeia e move um arquivo server-side de `_Inbox` para a pasta canônica no Drive."""
    inbox_id = config["inbox_folder_id"]
    inbox_items = [
        item for item in drive_ls(inbox_id, account=account)
        if item.get("mimeType") != FOLDER_MIME_TYPE
    ]

    matches = [item for item in inbox_items if item.get("id") == inbox_file_arg]
    if not matches:
        matches = [item for item in inbox_items if item.get("name") == inbox_file_arg]

    if len(matches) > 1:
        ids = ", ".join(str(m.get("id")) for m in matches)
        raise ValueError(
            f"Múltiplos arquivos com nome '{inbox_file_arg}' em _Inbox ({ids}). "
            "Informe o ID exato do arquivo no Drive."
        )
    if not matches:
        raise FileNotFoundError(
            f"Arquivo '{inbox_file_arg}' não encontrado em Drive _Inbox ({inbox_id})."
        )

    item = matches[0]
    file_id = str(item["id"])
    orig_name = str(item.get("name") or "")
    orig_path = Path(orig_name)

    category_key = _resolve_category(category, orig_name)
    sub_dir = CATEGORY_MAPPING[category_key]
    folder_entry = config["folders"][sub_dir]
    target_folder_id = str(folder_entry["id"])
    target_folder_url = str(folder_entry.get("url") or drive_folder_url(target_folder_id))

    if date_str:
        final_date = validate_iso_date(date_str)
    else:
        modified_raw = str(item.get("modifiedTime") or "")
        if len(modified_raw) < 10:
            raise ValueError(
                f"Data de modificação indisponível no Drive para '{orig_name}'. Informe --date AAAA-MM-DD."
            )
        final_date = validate_iso_date(modified_raw[:10])

    target_filename = build_target_filename(
        category=category_key,
        ext=orig_path.suffix,
        date_str=final_date,
        artist=artist,
        title=title,
        detail=detail,
        gym_type=gym_type,
        original_stem=orig_path.stem,
    )

    remote_items = drive_ls(target_folder_id, account=account)
    dest_exists = any(
        remote.get("mimeType") != FOLDER_MIME_TYPE
        and remote.get("name") == target_filename
        and remote.get("id") != file_id
        for remote in remote_items
    )

    result_info: Dict[str, Any] = {
        "success": True,
        "action": "dry-run" if is_dry_run else "inbox-triage",
        "backend": "gdrive",
        "account": account,
        "file_id": file_id,
        "category": category_key,
        "sub_dir": sub_dir,
        "original_name": orig_name,
        "source": f"gdrive://{account}/{config['root_folder_name']}/{config['inbox_folder_name']}/{orig_name}",
        "destination": f"gdrive://{account}/{config['root_folder_name']}/{sub_dir}/{target_filename}",
        "target_folder_id": target_folder_id,
        "target_folder_url": target_folder_url,
        "target_filename": target_filename,
        "destination_exists": dest_exists,
        "file_url": drive_file_url(item, file_id),
        "verified": False,
    }

    if is_dry_run:
        return result_info

    if dest_exists:
        raise FileExistsError(
            f"O arquivo '{target_filename}' já existe no Drive em '{sub_dir}' ({target_folder_id}). "
            "Operação cancelada para evitar duplicação acidental."
        )

    if orig_name != target_filename:
        run_gdrive(["mutate", "rename", file_id, target_filename, "--json"], account=account)

    run_gdrive(["mutate", "mv", file_id, target_folder_id, "--json"], account=account)

    info = drive_info(file_id, account=account)
    if info.get("name") != target_filename:
        raise RuntimeError(
            f"Verificação pós-triagem falhou para {file_id}: nome esperado '{target_filename}', obtido '{info.get('name')}'."
        )
    parents = info.get("parents") or []
    if target_folder_id not in parents:
        raise RuntimeError(
            f"Verificação pós-triagem falhou para {file_id}: pasta pai '{target_folder_id}' ausente em {parents}."
        )

    result_info["file_url"] = drive_file_url(info, file_id)
    result_info["verified"] = True
    return result_info


def migrate_local_directory(
    migrate_dir: str,
    config: Dict[str, Any],
    account: str,
    is_dry_run: bool = False,
    emit_progress: bool = True,
) -> Dict[str, Any]:
    """Migra de forma não destrutiva e idempotente as 4 subpastas canônicas para o Drive."""
    base_dir = Path(migrate_dir).expanduser().resolve()
    if not base_dir.is_dir():
        raise FileNotFoundError(f"Diretório para migração não encontrado: {base_dir}")

    entries: List[Dict[str, Any]] = []
    counts = {
        "total_files": 0,
        "uploaded": 0,
        "skipped_already_uploaded": 0,
        "would_upload": 0,
        "conflicts": 0,
        "errors": 0,
    }

    for sub_dir in CANONICAL_FOLDERS:
        folder_entry = config["folders"][sub_dir]
        folder_id = str(folder_entry["id"])
        folder_url = str(folder_entry.get("url") or drive_folder_url(folder_id))
        local_folder = base_dir / sub_dir

        remote_items = [
            item for item in drive_ls(folder_id, account=account)
            if item.get("mimeType") != FOLDER_MIME_TYPE
        ]
        remote_by_name: Dict[str, List[Dict[str, Any]]] = {}
        for item in remote_items:
            name = str(item.get("name") or "")
            if name:
                remote_by_name.setdefault(name, []).append(item)

        if not local_folder.is_dir():
            continue

        local_files = sorted(
            (p for p in local_folder.iterdir() if p.is_file()),
            key=lambda p: p.name.lower(),
        )

        for local_file in local_files:
            counts["total_files"] += 1
            local_size = local_file.stat().st_size
            matches = remote_by_name.get(local_file.name, [])

            item_report: Dict[str, Any] = {
                "sub_dir": sub_dir,
                "target_folder_id": folder_id,
                "target_folder_url": folder_url,
                "name": local_file.name,
                "local_path": str(local_file),
                "size_bytes": local_size,
                "size_formatted": format_file_size(local_size),
                "verified": False,
            }

            if len(matches) > 1:
                counts["conflicts"] += 1
                item_report["status"] = "conflict"
                item_report["error"] = (
                    f"Existem {len(matches)} arquivos com o mesmo nome '{local_file.name}' no Drive ({folder_id})."
                )
                entries.append(item_report)
                continue

            if len(matches) == 1:
                remote = matches[0]
                remote_id = str(remote.get("id") or "")
                try:
                    remote_size = int(remote.get("size")) if remote.get("size") is not None else -1
                except (TypeError, ValueError):
                    remote_size = -1

                if remote_size == local_size:
                    counts["skipped_already_uploaded"] += 1
                    item_report["status"] = "skipped_already_uploaded"
                    item_report["file_id"] = remote_id
                    item_report["web_url"] = drive_file_url(remote, remote_id)
                    item_report["verified"] = True
                else:
                    counts["conflicts"] += 1
                    item_report["status"] = "conflict"
                    item_report["file_id"] = remote_id
                    item_report["error"] = (
                        f"Conflito de tamanho para '{local_file.name}': "
                        f"local={local_size} bytes, Drive={remote_size} bytes."
                    )
                entries.append(item_report)
                continue

            if is_dry_run:
                counts["would_upload"] += 1
                item_report["status"] = "would_upload"
                entries.append(item_report)
                continue

            if emit_progress:
                print(
                    f"[UPLOAD] {sub_dir}/{local_file.name} ({item_report['size_formatted']}) -> {folder_id}...",
                    flush=True,
                )

            try:
                info = upload_file_to_drive(local_file, parent_id=folder_id, account=account)
                file_id = str(info["id"])
                counts["uploaded"] += 1
                item_report["status"] = "uploaded"
                item_report["file_id"] = file_id
                item_report["web_url"] = drive_file_url(info, file_id)
                item_report["verified"] = True
                if emit_progress:
                    print(
                        f"  [OK] Verificado ({local_size} bytes): {item_report['web_url']}",
                        flush=True,
                    )
            except Exception as err:
                counts["errors"] += 1
                item_report["status"] = "error"
                item_report["error"] = str(err)
                if emit_progress:
                    print(f"  [ERRO] {err}", flush=True)

            entries.append(item_report)

    has_failures = counts["conflicts"] > 0 or counts["errors"] > 0
    return {
        "success": not has_failures,
        "action": "dry-run" if is_dry_run else "migrate-local",
        "non_destructive": True,
        "account": account,
        "source_base": str(base_dir),
        "root_folder_id": config["root_folder_id"],
        "root_folder_url": config["root_folder_url"],
        "summary": counts,
        "files": entries,
    }


def print_migration_report(report: Dict[str, Any]) -> None:
    """Exibe o relatório consolidado de `--migrate-local` em terminal."""
    sep = "=" * 108
    sub_sep = "-" * 108
    s = report["summary"]
    mode_label = "SIMULAÇÃO / DRY-RUN" if report["action"] == "dry-run" else "MIGRAÇÃO NÃO DESTRUTIVA"

    print(sep)
    print(f"[{mode_label}] {report['source_base']} -> Google Drive ({report['account']})")
    print(f"Raiz Drive: {report['root_folder_url']}")
    print(sep)

    for item in report["files"]:
        status = item["status"]
        line = (
            f"[{status}] {item['sub_dir']}/{item['name']} "
            f"({item['size_formatted']}) -> {item['target_folder_id']}"
        )
        if item.get("web_url"):
            line += f" | {item['web_url']}"
        if item.get("error"):
            line += f" | ERRO: {item['error']}"
        print(line)

    print(sub_sep)
    print(
        f"Total: {s['total_files']} | Enviados: {s['uploaded']} | "
        f"Já no Drive (pulados): {s['skipped_already_uploaded']} | "
        f"Para enviar: {s['would_upload']} | Conflitos: {s['conflicts']} | Erros: {s['errors']}"
    )
    print(f"Arquivos locais preservados (não destrutivo): {report['non_destructive']}")
    print(sep + "\n")


def build_parser() -> argparse.ArgumentParser:
    """Constrói os argumentos da CLI."""
    parser = argparse.ArgumentParser(
        description="Triagem, padronização ISO e envio verificado de mídias de progresso pessoal.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Configuração e Conta
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Caminho do JSON de configuração (padrão: ~/.gemini/config/registrar-progresso.json).",
    )
    parser.add_argument(
        "--account",
        type=str,
        default=None,
        help="Conta Google para AGY_ACCOUNT (ou use PROGRESSO_GDRIVE_ACCOUNT / config existente).",
    )

    # Modos e Fontes
    parser.add_argument(
        "--init-drive",
        action="store_true",
        help="Cria/garante a árvore Progresso_e_Evolucao/ + _Inbox no Drive e grava a config local.",
    )
    parser.add_argument(
        "--scan",
        action="store_true",
        help="Varre a Área de Trabalho (ou diretório --source) buscando mídias pendentes.",
    )
    parser.add_argument(
        "--include-downloads",
        action="store_true",
        help="Inclui a pasta Downloads na varredura (--scan) e na busca de --file.",
    )
    parser.add_argument(
        "--scan-inbox",
        action="store_true",
        help="Lista mídias pendentes na pasta _Inbox do Google Drive.",
    )
    parser.add_argument(
        "--source",
        type=str,
        default=None,
        help="Diretório de origem local das mídias (padrão: Desktop ativo do sistema).",
    )
    parser.add_argument(
        "--dest",
        type=str,
        default=None,
        help="Diretório base local de destino (ativa fallback local em vez do Drive).",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="Usa o destino local (~/Documents/Progresso_e_Evolucao ou --dest) em vez do Drive.",
    )

    # Identificação do Arquivo e Metadados
    parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="Nome ou caminho do arquivo local específico a processar.",
    )
    parser.add_argument(
        "--inbox-file",
        type=str,
        default=None,
        help="ID ou nome exato do arquivo em Drive _Inbox para renomear e mover server-side.",
    )
    parser.add_argument(
        "--migrate-local",
        type=str,
        default=None,
        help="Migra de forma não destrutiva e idempotente as 4 subpastas canônicas sob DIR para o Drive.",
    )
    parser.add_argument(
        "--category",
        type=str,
        default=None,
        help="Categoria de destino: piano, guitarra, academia-video, academia-foto.",
    )
    parser.add_argument(
        "--artist",
        type=str,
        default=None,
        help="Nome do artista/compositor (para mídias de música).",
    )
    parser.add_argument(
        "--title",
        type=str,
        default=None,
        help="Título da música ou exercício/postura de academia.",
    )
    parser.add_argument(
        "--detail",
        type=str,
        default=None,
        help="Detalhe complementar (ex: '3rd Movement', 'Solo', '120kg', 'Frontal').",
    )
    parser.add_argument(
        "--type",
        dest="gym_type",
        type=str,
        default=None,
        help="Tipo de registro para academia (padrão: Execucao para vídeo, Foto para fotos).",
    )
    parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Data ISO (AAAA-MM-DD) do registro. Se omitido, usa a data de modificação.",
    )

    # Ações e Modos de Saída
    parser.add_argument(
        "--keep-local",
        action="store_true",
        help="Mantém o arquivo local original após upload verificado para o Drive.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula a operação e exibe o 'De -> Para' sem alterar arquivos locais ou no Drive.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Imprime o resultado em formato JSON estruturado.",
    )

    return parser


def _print_error(err: Exception, as_json: bool, prefix: str = "Erro") -> None:
    """Exibe erro em JSON ou stderr conforme modo de saída."""
    if as_json:
        print(json.dumps({"success": False, "error": str(err)}, ensure_ascii=False, indent=2))
    else:
        sys.stderr.write(f"{prefix}: {err}\n")


def _resolve_init_account(account_arg: Optional[str], config_path: Path) -> str:
    """Resolve a conta Google para `--init-drive` sem expor e-mail pessoal no código."""
    for candidate in (
        account_arg,
        os.environ.get("PROGRESSO_GDRIVE_ACCOUNT"),
        os.environ.get("AGY_ACCOUNT"),
    ):
        if candidate and candidate.strip():
            return candidate.strip()

    if config_path.is_file():
        try:
            with config_path.open("r", encoding="utf-8") as fh:
                existing = json.load(fh)
            if isinstance(existing, dict):
                existing_account = existing.get("account")
                if isinstance(existing_account, str) and existing_account.strip():
                    return existing_account.strip()
        except (OSError, json.JSONDecodeError):
            pass

    raise ValueError("Conta Google não informada. Passe --account <email> ou defina PROGRESSO_GDRIVE_ACCOUNT.")


def main() -> None:
    """Ponto de entrada principal da CLI."""
    parser = build_parser()
    args = parser.parse_args()

    selected_modes = [
        name
        for name, active in (
            ("--init-drive", args.init_drive),
            ("--scan", args.scan),
            ("--scan-inbox", args.scan_inbox),
            ("--file", bool(args.file)),
            ("--inbox-file", bool(args.inbox_file)),
            ("--migrate-local", bool(args.migrate_local)),
        )
        if active
    ]
    if len(selected_modes) > 1:
        err = ValueError(
            f"Use apenas um modo por execução; recebidos: {', '.join(selected_modes)}."
        )
        _print_error(err, args.json)
        sys.exit(1)

    config_path = get_config_path(args.config)

    # Modo 1: Bootstrap da estrutura no Google Drive (--init-drive)
    if args.init_drive:
        try:
            account = _resolve_init_account(args.account, config_path)
            config_data = init_drive_structure(config_path, account=account)
            if args.json:
                print(
                    json.dumps(
                        {"success": True, "config_path": str(config_path), "config": config_data},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print("=" * 88)
                print("[GOOGLE DRIVE INICIALIZADO COM SUCESSO]")
                print("=" * 88)
                print(f"Conta:       {config_data['account']}")
                print(f"Config:      {config_path}")
                print(f"Pasta Raiz:  {config_data['root_folder_name']} -> {config_data['root_folder_url']}")
                print(f"_Inbox:      {config_data['inbox_folder_name']} -> {config_data['inbox_folder_url']}")
                for rel_path, entry in config_data["folders"].items():
                    print(f"  - {rel_path:<28} {entry['id']} | {entry['url']}")
                print("=" * 88 + "\n")
        except Exception as err:
            _print_error(err, args.json)
            sys.exit(1)
        return

    # Modo 2: Varredura local (--scan ou padrão quando nenhum outro modo é passado)
    if args.scan or not selected_modes:
        try:
            source_dir = detect_desktop_dir(args.source)
            scan_dirs = [source_dir]
            if args.include_downloads:
                scan_dirs.append(detect_downloads_dir())

            files = scan_local_sources(scan_dirs)
            if args.json:
                output: Dict[str, Any] = {
                    "source_directory": str(source_dir),
                    "scanned_directories": [str(d.resolve()) for d in dict.fromkeys(scan_dirs)],
                    "files_count": len(files),
                    "files": files,
                }
                if args.local or args.dest:
                    output["destination_base"] = str(detect_base_dest_dir(args.dest))
                print(json.dumps(output, ensure_ascii=False, indent=2))
            else:
                print_scan_table(files, list(dict.fromkeys(d.resolve() for d in scan_dirs)))
        except Exception as err:
            _print_error(err, args.json, prefix="Erro de diretório")
            sys.exit(1)
        return

    # Modo 3: Varredura de Drive _Inbox (--scan-inbox)
    if args.scan_inbox:
        try:
            config = load_drive_config(config_path)
            account = args.account or str(config["account"])
            files = scan_drive_inbox(config, account=account)
            if args.json:
                print(
                    json.dumps(
                        {
                            "account": account,
                            "inbox_folder_id": config["inbox_folder_id"],
                            "inbox_folder_url": config["inbox_folder_url"],
                            "files_count": len(files),
                            "files": files,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print_inbox_table(files, config)
        except Exception as err:
            _print_error(err, args.json)
            sys.exit(1)
        return

    # Modo 4: Migração em lote não destrutiva (--migrate-local)
    if args.migrate_local:
        try:
            config = load_drive_config(config_path)
            account = args.account or str(config["account"])
            report = migrate_local_directory(
                migrate_dir=args.migrate_local,
                config=config,
                account=account,
                is_dry_run=args.dry_run,
                emit_progress=not args.json,
            )
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print_migration_report(report)
            if not report["success"]:
                sys.exit(1)
        except Exception as err:
            _print_error(err, args.json)
            sys.exit(1)
        return

    # Modo 5: Triagem server-side em Drive _Inbox (--inbox-file)
    if args.inbox_file:
        try:
            config = load_drive_config(config_path)
            account = args.account or str(config["account"])
            result = process_inbox_file_action(
                inbox_file_arg=args.inbox_file,
                config=config,
                account=account,
                category=args.category,
                date_str=args.date,
                artist=args.artist,
                title=args.title,
                detail=args.detail,
                gym_type=args.gym_type,
                is_dry_run=args.dry_run,
            )
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                if args.dry_run:
                    print("=" * 80)
                    print("[SIMULAÇÃO / DRY-RUN _INBOX] Nenhuma alteração foi realizada no Drive:")
                    print("=" * 80)
                    print(f"ID:       {result['file_id']}")
                    print(f"Origem:   {result['source']}")
                    print(f"Destino:  {result['destination']}")
                    print(f"Pasta:    {result['sub_dir']} ({result['target_folder_id']})")
                    print(f"Nome:     {result['target_filename']}")
                    if result.get("destination_exists"):
                        print("Status:   [ALERTA] Arquivo de destino já existe no Drive! Operação será bloqueada.")
                    else:
                        print("Status:   Pronto para renomeação e movimentação server-side.")
                    print("=" * 80 + "\n")
                else:
                    print("=" * 80)
                    print("[TRIAGEM DRIVE _INBOX CONCLUÍDA COM SUCESSO]")
                    print("=" * 80)
                    print(f"ID:       {result['file_id']}")
                    print(f"Origem:   {result['source']}")
                    print(f"Destino:  {result['destination']}")
                    print(f"Link:     {result['file_url']}")
                    print("=" * 80 + "\n")
        except Exception as err:
            _print_error(err, args.json)
            sys.exit(1)
        return

    # Modo 6: Processamento de arquivo local (--file) -> Drive (padrão) ou Local (--local / --dest)
    try:
        source_dir = detect_desktop_dir(args.source)
        extra_dirs = [detect_downloads_dir()] if args.include_downloads else None
        source_file = resolve_source_file(args.file, source_dir, extra_dirs=extra_dirs)
        category = _resolve_category(args.category, source_file.name)
        is_dry_run = args.dry_run

        if args.local or args.dest:
            base_dest_dir = detect_base_dest_dir(args.dest)
            result = process_file_local_action(
                source_file=source_file,
                category=category,
                base_dest_dir=base_dest_dir,
                date_str=args.date,
                artist=args.artist,
                title=args.title,
                detail=args.detail,
                gym_type=args.gym_type,
                is_dry_run=is_dry_run,
            )
        else:
            config = load_drive_config(config_path)
            account = args.account or str(config["account"])
            result = process_file_drive_action(
                source_file=source_file,
                category=category,
                config=config,
                account=account,
                date_str=args.date,
                artist=args.artist,
                title=args.title,
                detail=args.detail,
                gym_type=args.gym_type,
                is_dry_run=is_dry_run,
                keep_local=args.keep_local,
            )

        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            if is_dry_run:
                print("=" * 80)
                print("[SIMULAÇÃO / DRY-RUN] Nenhuma alteração foi realizada:")
                print("=" * 80)
                print(f"Backend:  {result['backend']}")
                print(f"Origem:   {result['source']}")
                print(f"Destino:  {result['destination']}")
                print(f"Pasta:    {result['sub_dir']}")
                print(f"Nome:     {result['target_filename']}")
                if result.get("destination_exists"):
                    print("Status:   [ALERTA] Arquivo de destino já existe! A operação será bloqueada")
                    print("          para evitar sobrescrita ou duplicação acidental.")
                else:
                    print("Status:   Pronto para execução.")
                print("=" * 80 + "\n")
            else:
                print("=" * 80)
                if result["backend"] == "gdrive":
                    print("[UPLOAD VERIFICADO PARA GOOGLE DRIVE COM SUCESSO]")
                else:
                    print("[MOVIMENTAÇÃO LOCAL CONCLUÍDA COM SUCESSO]")
                print("=" * 80)
                print(f"Origem:   {result['source']}")
                print(f"Destino:  {result['destination']}")
                if result["backend"] == "gdrive":
                    print(f"Tamanho:  {result['size_formatted']} ({result['size_bytes']} bytes, verificado)")
                    print(f"Local:    {'removido' if result['local_deleted'] else 'mantido (--keep-local)'}")
                print(f"Link:     {result['file_url']}")
                print("=" * 80 + "\n")

    except Exception as err:
        _print_error(err, args.json)
        sys.exit(1)


if __name__ == "__main__":
    main()
