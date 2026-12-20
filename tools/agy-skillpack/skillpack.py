#!/usr/bin/env python3
"""Switches the active Antigravity skill pack: `mine` (your plugins), `tlc` (the Tech Leads Club
skills listed in tlc.txt) or `both`.

Usage:
  agy-skillpack use <mine|tlc|both> [--dry-run] [--tlc-clone PATH]
  agy-skillpack <mine|tlc|both> [--dry-run] [--tlc-clone PATH]    # shorthand for `use`
  agy-skillpack status [--tlc-clone PATH]                         # also default with no args
  agy-skillpack list [mine|tlc|both] [--tlc-clone PATH]
  agy-skillpack update tlc [--apply] [--tlc-clone PATH]

How packs map to Antigravity plugins:
  mine  your installed plugins enabled; `tlc-agy-pack` disabled; `agy-skillpack` enabled
  tlc   your installed plugins disabled; `tlc-agy-pack` enabled; `agy-skillpack` enabled
  both  your installed plugins enabled; `tlc-agy-pack` enabled; `agy-skillpack` enabled
        (a skill name present in both your plugins and the TLC list is a configuration error)

Generated plugins are built outside every repository under ~/.cache/agy-skillpack/ and installed
with `agy plugin install <dir>` (real copies, because Antigravity ignores symlinked plugins).
Third-party plugins (other than `tlc-agy-pack`) and standalone skills in ~/.agents/skills are
never modified. Nothing from the TLC clone is ever executed; `update tlc` only runs git commands.

State: ~/.gemini/skillpack.json (keys: pack, changed, tlc_commit, tlc_clone, disabled_plugins).
A missing file means `mine`; a corrupt file exits 2 (for `status` too).
Environment:
  SKILLPACK_HOME          (testing only) replaces the user's home directory
  AGY_SKILLPACK_TLC_CLONE optional path to the TLC clone
  AGY_SKILLPACK_TLC_LIST  (testing only) overrides tools/agy-skillpack/tlc.txt
  AGY_BIN                 (testing only) overrides the `agy` binary path

Output: one line per action (`ok | write | enable | disable | skip | warn`), plus summary lines
(`pack | note | git | plugins | skills`). `--dry-run` prints the same lines and changes nothing.
Errors go to stderr as `error  <message>`.
Exit codes:
  0  ok
  1  an action failed (state not saved), or `update tlc` refused because the clone has local changes
  2  bad usage or configuration (including name collisions or corrupt state), before any change
"""
from __future__ import annotations

import argparse
import copy
import filecmp
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

TOOL_DIR = Path(__file__).resolve().parent
REPO = TOOL_DIR.parent.parent
CORE_PLUGIN_NAME = "gabriel-agy-suite"
SWITCHER_PLUGIN_NAME = "agy-skillpack"
TLC_PLUGIN_NAME = "tlc-agy-pack"
SWITCHER_SKILL_NAME = "skillpack"
TLC_REPO_URL = "https://github.com/tech-leads-club/agent-skills"
PACKS = ("mine", "tlc", "both")
TLC_PACKS = ("tlc", "both")
IGNORED_NAMES = {"__pycache__"}
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
CATALOG_REL = Path("packages") / "skills-catalog" / "skills"
SKILL_TEMPLATE = TOOL_DIR / "SKILL.md.tmpl"
DEFAULT_STATE = {
    "pack": "mine",
    "changed": None,
    "tlc_commit": None,
    "tlc_clone": None,
    "disabled_plugins": [],
}

_DOCTOR_CACHE = None


class Usage(Exception):
    """Bad arguments or configuration (exit 2)."""


class ActionError(Exception):
    """Runtime action failure (exit 1)."""


# ---------- doctor reuse (no duplicated ownership logic) ----------

def _load_doctor():
    global _DOCTOR_CACHE
    if _DOCTOR_CACHE is not None:
        return _DOCTOR_CACHE
    doctor_path = REPO / "skills" / "doctor" / "scripts" / "doctor.py"
    if not doctor_path.is_file():
        raise Usage(f"{doctor_path} not found; cannot determine plugin ownership")
    spec = importlib.util.spec_from_file_location("_gabriel_agy_suite_doctor", doctor_path)
    if spec is None or spec.loader is None:
        raise Usage(f"cannot load {doctor_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _DOCTOR_CACHE = mod
    return mod


# ---------- paths & small helpers ----------

def user_home() -> Path:
    override = os.environ.get("SKILLPACK_HOME")
    return Path(override).expanduser() if override else Path.home()


def tlc_list_path() -> Path:
    override = os.environ.get("AGY_SKILLPACK_TLC_LIST")
    return Path(override).expanduser() if override else (TOOL_DIR / "tlc.txt")


def agy_bin() -> str:
    override = os.environ.get("AGY_BIN")
    if override:
        return override
    found = shutil.which("agy")
    if found:
        return found
    return str(Path.home() / ".gemini" / "bin" / ("agy.exe" if os.name == "nt" else "agy"))


def inside(target: str, root: str) -> bool:
    return target == root or target.startswith(root.rstrip(os.sep) + os.sep)


def dump_json(data) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def write_text_atomic(path: Path, text: str, default_mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    real = path.resolve()
    mode = stat.S_IMODE(real.stat().st_mode) if real.exists() else default_mode
    fd, tmp = tempfile.mkstemp(dir=str(real.parent), prefix=real.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, str(real))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def run_cmd(cmd: list[str], timeout: int = 60) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)


def run_git(clone: Path, *args: str) -> tuple[int, str]:
    code, out, err = run_cmd(["git", "-C", str(clone), *args], timeout=60)
    if code != 0:
        return code, (err or out).strip()
    return 0, out.rstrip("\n")


def frontmatter_name(skill_md: Path):
    try:
        text = skill_md.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    if not m:
        return None
    nm = re.search(r"^name:\s*['\"]?([^\s'\"]+)['\"]?", m.group(1), re.M)
    return nm.group(1) if nm else None


def skill_identifiers(skill_dir: Path) -> set[str]:
    ids = {skill_dir.name}
    fm_name = frontmatter_name(skill_dir / "SKILL.md")
    if fm_name:
        ids.add(fm_name)
    return ids


def dir_trees_equal(src: Path, dst: Path) -> bool:
    if not (src.is_dir() and dst.is_dir()):
        return False
    cmp = filecmp.dircmp(str(src), str(dst), ignore=list(IGNORED_NAMES))
    return _dircmp_equal(cmp)


def _dircmp_equal(cmp: filecmp.dircmp) -> bool:
    if cmp.left_only or cmp.right_only or cmp.diff_files or cmp.funny_files:
        return False
    return all(_dircmp_equal(sub) for sub in cmp.subdirs.values())


# ---------- configuration & discovery (read-only) ----------

def detect_tlc_clone(cli_clone, state: dict, home: Path):
    """Locate the TLC clone: CLI flag > env var > state > standard workspace folders."""
    explicit = cli_clone or os.environ.get("AGY_SKILLPACK_TLC_CLONE")
    if explicit:
        return Path(os.path.expanduser(explicit)).resolve(), True

    recorded = state.get("tlc_clone") if isinstance(state, dict) else None
    if isinstance(recorded, str) and recorded.strip():
        cand = Path(os.path.expanduser(recorded)).resolve()
        if cand.is_dir():
            return cand, False

    candidates = [
        home / "Workspace" / "pessoal" / "tlc-agent-skills",
        home / "AI_Workspace" / "tlc-agent-skills",
        home / "dev" / "pessoal" / "tlc-agent-skills",
    ]
    if os.name == "nt" and not os.environ.get("SKILLPACK_HOME"):
        candidates.append(Path("C:/projetos/Projetos_Pessoais/tlc-agent-skills"))
    for cand in candidates:
        if cand.is_dir():
            return cand.resolve(), False
    return None, False


def require_tlc_clone(cli_clone, state: dict, home: Path) -> Path:
    clone, _ = detect_tlc_clone(cli_clone, state, home)
    if clone is None:
        raise Usage(
            "TLC clone not found; clone https://github.com/tech-leads-club/agent-skills into "
            "~/Workspace/pessoal/tlc-agent-skills or ~/AI_Workspace/tlc-agent-skills, "
            "or pass --tlc-clone PATH (or set AGY_SKILLPACK_TLC_CLONE)"
        )
    if not clone.is_dir():
        raise Usage(f"TLC clone not found: {clone}")
    if not (clone / CATALOG_REL).is_dir():
        raise Usage(f"{clone} has no {CATALOG_REL}; is it the Tech Leads Club agent-skills repo?")
    return clone


def read_tlc_list() -> list[str]:
    path = tlc_list_path()
    if not path.is_file():
        raise Usage(f"{path} not found (the TLC skills to package, one name per line)")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise Usage(f"{path}: {exc}")
    names: list[str] = []
    for raw in text.splitlines():
        line = re.sub(r"\s#.*$", "", raw).strip()
        if not line or line.startswith("#"):
            continue
        if line != "*" and not NAME_RE.match(line):
            raise Usage(f"{path}: invalid skill name {line!r}")
        if line not in names:
            names.append(line)
    if not names:
        raise Usage(f"{path} lists no skills")
    return names


def index_tlc_catalog(clone: Path) -> tuple[dict[str, Path], list[str]]:
    found: dict[str, Path] = {}
    repeated: list[str] = []
    catalog_dir = clone / CATALOG_REL
    try:
        for category in sorted(catalog_dir.iterdir()):
            if not category.is_dir() or category.name.startswith("."):
                continue
            for skill in sorted(category.iterdir()):
                if skill.name.startswith(".") or not skill.is_dir():
                    continue
                if not (skill / "SKILL.md").is_file():
                    continue
                if skill.name in found:
                    repeated.append(skill.name)
                    continue
                found[skill.name] = skill.resolve()
    except OSError as exc:
        raise Usage(f"{catalog_dir}: {exc}")
    return found, repeated


def read_core_metadata(plugins_dir: Path) -> dict:
    """Read author, repository, and version from Core's plugin.json (installed or repo)."""
    for candidate in (REPO / "plugin.json", plugins_dir / CORE_PLUGIN_NAME / "plugin.json"):
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError):
                pass
    return {}


def render_switcher_files(plugins_dir: Path) -> tuple[str, str]:
    """Return (plugin.json text, skills/skillpack/SKILL.md text) for `agy-skillpack`."""
    if not SKILL_TEMPLATE.is_file():
        raise Usage(f"{SKILL_TEMPLATE} not found")
    try:
        skill_text = SKILL_TEMPLATE.read_text(encoding="utf-8")
    except OSError as exc:
        raise Usage(f"{SKILL_TEMPLATE}: {exc}")
    core_meta = read_core_metadata(plugins_dir)
    author = core_meta.get("author") or {"name": "Gabriel Amaro"}
    repository = core_meta.get("repository") or "https://github.com/gabrielsnamaro/gabriel-agy-suite"
    version = str(core_meta.get("version") or "1.0.0")
    manifest = {
        "name": SWITCHER_PLUGIN_NAME,
        "displayName": "Antigravity Skill Pack Switcher",
        "version": version,
        "description": "Switches between your Antigravity plugins and the Tech Leads Club skills pack (mine, tlc, or both).",
        "author": author,
        "repository": repository,
    }
    return dump_json(manifest), skill_text


def render_tlc_manifest(tlc_commit: str) -> str:
    manifest = {
        "name": TLC_PLUGIN_NAME,
        "displayName": "Tech Leads Club Skills Pack",
        "version": f"0.1.0+{tlc_commit}",
        "description": "Selected Tech Leads Club agent skills packaged for Antigravity by agy-skillpack.",
        "author": {
            "name": "Tech Leads Club",
        },
        "repository": TLC_REPO_URL,
        "license": "MIT",
    }
    return dump_json(manifest)


def extract_version_commit(version):
    if not isinstance(version, str) or "+" not in version:
        return None
    commit = version.split("+", 1)[1].strip()
    return commit or None


def discover_standalone_skills(home: Path) -> list[str]:
    """Read-only scan of ~/.agents/skills; never modifies that directory."""
    standalone_dir = home / ".agents" / "skills"
    if not standalone_dir.is_dir():
        return []
    names = []
    try:
        for entry in sorted(standalone_dir.iterdir()):
            if entry.is_dir() and (entry / "SKILL.md").is_file():
                names.append(entry.name)
    except OSError:
        return []
    return names


def scan_plugin_skills(plugin_dir: Path) -> dict[str, Path]:
    skills_root = plugin_dir / "skills"
    found: dict[str, Path] = {}
    if not skills_root.is_dir():
        return found
    for entry in sorted(skills_root.iterdir()):
        if entry.name.startswith(".") or entry.name in IGNORED_NAMES:
            continue
        if entry.is_dir() and (entry / "SKILL.md").is_file():
            found[entry.name] = entry
    return found


class Plan:
    """Validated plan for a pack, computed before making any change."""

    def __init__(self, pack: str):
        self.pack = pack
        self.own_skills: dict[str, Path] = {}      # skill folder -> path in installed own plugin
        self.tlc_skills: dict[str, Path] = {}      # skill folder -> path in TLC clone
        self.warnings: list[tuple[str, str]] = []
        self.tlc_clone: Path | None = None
        self.tlc_commit: str | None = None
        self.tlc_license: Path | None = None


class Switcher:
    def __init__(self, dry_run: bool, cli_clone=None):
        self.dry_run = dry_run
        self.cli_clone = cli_clone
        self.home = user_home()
        self.gemini_dir = self.home / ".gemini"
        self.plugins_dir = self.gemini_dir / "config" / "plugins"
        self.state_path = self.gemini_dir / "skillpack.json"
        self.cache_dir = self.home / ".cache" / "agy-skillpack"
        self.agy = agy_bin()
        self.doctor = _load_doctor()
        self.errors = 0
        self.state: dict = copy.deepcopy(DEFAULT_STATE)
        self.state_on_disk: dict | None = None

    # ---------- output ----------

    def emit(self, action: str, text: str, target=None) -> None:
        line = f"{action:<7} {text}"
        if target is not None:
            line += f" -> {target}"
        print(line, flush=True)

    def fail(self, message: str) -> None:
        self.errors += 1
        print(f"error  {message}", file=sys.stderr, flush=True)

    def show(self, path) -> str:
        text = str(path)
        home = str(self.home)
        return "~" + text[len(home):] if inside(text, home) else text

    # ---------- state ----------

    def load_state(self) -> None:
        if not self.state_path.is_file():
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise Usage(f"{self.state_path}: {exc}")
        if not isinstance(data, dict) or data.get("pack") not in PACKS:
            raise Usage(
                f'{self.state_path}: expected a JSON object with "pack" one of {", ".join(PACKS)}'
            )
        disabled = data.get("disabled_plugins", [])
        if not isinstance(disabled, list) or not all(isinstance(p, str) for p in disabled):
            raise Usage(f'{self.state_path}: "disabled_plugins" must be a list of plugin names')
        self.state_on_disk = copy.deepcopy(data)
        self.state = {**DEFAULT_STATE, **data, "disabled_plugins": list(disabled)}

    # ---------- plugin discovery (via doctor.py) ----------

    def discover_plugins(self) -> tuple[list[tuple[str, Path]], set[str], list[tuple[str, Path]]]:
        """Return (all_installed, own_names_set, own_toggleable_installed)."""
        raw_installed = self.doctor._discover_installed_plugins(str(self.plugins_dir))
        installed = [(name, Path(p)) for name, p in raw_installed]
        installed_core = self.plugins_dir / CORE_PLUGIN_NAME
        core_root = str(installed_core) if (installed_core / "plugin.json").is_file() else str(REPO)
        own_set = set(self.doctor._own_plugins(raw_installed, core_root=core_root))
        own_toggleable = [
            (name, path) for name, path in installed
            if name in own_set and name != SWITCHER_PLUGIN_NAME
        ]
        return installed, own_set, own_toggleable

    def query_agy_plugins(self) -> dict[str, dict]:
        code, out, err = run_cmd([self.agy, "plugin", "list", "--json"], timeout=30)
        if code != 0:
            detail = (err or out).strip() or f"exit {code}"
            raise ActionError(f"cannot run `{self.agy} plugin list --json`: {detail}")
        try:
            items = json.loads(out)
        except ValueError as exc:
            raise ActionError(f"invalid JSON from `agy plugin list --json`: {exc}")
        if not isinstance(items, list):
            raise ActionError("unexpected output from `agy plugin list --json`")
        return {item["name"]: item for item in items if isinstance(item, dict) and item.get("name")}

    def query_agy_plugins_quiet(self):
        try:
            return self.query_agy_plugins()
        except ActionError as exc:
            self.emit("warn", str(exc))
            return None

    # ---------- planning & collision detection (exit 2 before any change) ----------

    def collect_own_skills(self, own_toggleable: list[tuple[str, Path]]) -> tuple[dict[str, Path], set[str]]:
        skills: dict[str, Path] = {}
        identifiers: set[str] = set()
        for _, inst_dir in own_toggleable:
            for name, skill_dir in scan_plugin_skills(inst_dir).items():
                skills.setdefault(name, skill_dir)
                identifiers |= skill_identifiers(skill_dir)
        return skills, identifiers

    def build_plan(self, pack: str, with_commit: bool = False) -> Plan:
        plan = Plan(pack)
        _, _, own_toggleable = self.discover_plugins()
        own_skills, own_ids = self.collect_own_skills(own_toggleable)
        plan.own_skills = own_skills

        if pack == "mine":
            return plan

        clone = require_tlc_clone(self.cli_clone, self.state, self.home)
        listed = read_tlc_list()
        catalog, repeated = index_tlc_catalog(clone)
        for name in repeated:
            plan.warnings.append(
                ("warn", f"{name} exists in more than one TLC category; keeping the first")
            )
        names = sorted(catalog) if "*" in listed else listed
        tlc_skills: dict[str, Path] = {}
        tlc_ids: set[str] = set()
        for name in names:
            if name in catalog:
                tlc_skills[name] = catalog[name]
                tlc_ids |= skill_identifiers(catalog[name])
            else:
                plan.warnings.append(
                    ("warn", f"{name} ({tlc_list_path().name}) not found in the TLC clone, skipped")
                )

        if SWITCHER_SKILL_NAME in tlc_ids:
            raise Usage(
                f"name collision: TLC has a skill named {SWITCHER_SKILL_NAME}, which "
                f"{SWITCHER_PLUGIN_NAME} keeps in every mode"
            )
        if pack == "both":
            clash = sorted((own_ids | {SWITCHER_SKILL_NAME}) & tlc_ids)
            if clash:
                raise Usage("name collision between the packs: " + ", ".join(clash))

        plan.tlc_clone = clone
        plan.tlc_skills = tlc_skills
        lic = clone / "LICENSE"
        if lic.is_file():
            plan.tlc_license = lic
        else:
            plan.warnings.append(("warn", f"LICENSE not found in TLC clone {clone}"))

        if with_commit:
            code, out = run_git(clone, "rev-parse", "--short", "HEAD")
            if code != 0 or not out:
                raise Usage(f"{clone}: cannot read the TLC commit ({out})")
            plan.tlc_commit = out
        return plan

    # ---------- generated plugin matching & building ----------

    def _switcher_matches(self, expected_manifest: str, expected_skill: str) -> bool:
        inst = self.plugins_dir / SWITCHER_PLUGIN_NAME
        if not inst.is_dir() or inst.is_symlink():
            return False
        try:
            top = {p.name for p in inst.iterdir() if p.name not in IGNORED_NAMES}
            if top != {"plugin.json", "skills"}:
                return False
            if (inst / "plugin.json").read_text(encoding="utf-8") != expected_manifest:
                return False
            skills_dir = inst / "skills"
            skill_entries = {p.name for p in skills_dir.iterdir() if p.name not in IGNORED_NAMES}
            if skill_entries != {SWITCHER_SKILL_NAME}:
                return False
            skill_md = skills_dir / SWITCHER_SKILL_NAME / "SKILL.md"
            if skill_md.read_text(encoding="utf-8") != expected_skill:
                return False
            inner = {p.name for p in (skills_dir / SWITCHER_SKILL_NAME).iterdir()
                     if p.name not in IGNORED_NAMES}
            return inner == {"SKILL.md"}
        except OSError:
            return False

    def _tlc_matches(self, expected_manifest: str, license_src: Path | None,
                     tlc_skills: dict[str, Path]) -> bool:
        inst = self.plugins_dir / TLC_PLUGIN_NAME
        if not inst.is_dir() or inst.is_symlink():
            return False
        try:
            expected_top = {"plugin.json", "skills"}
            if license_src is not None and license_src.is_file():
                expected_top.add("LICENSE")
            top = {p.name for p in inst.iterdir() if p.name not in IGNORED_NAMES}
            if top != expected_top:
                return False
            if (inst / "plugin.json").read_text(encoding="utf-8") != expected_manifest:
                return False
            if license_src is not None and license_src.is_file():
                if (inst / "LICENSE").read_bytes() != license_src.read_bytes():
                    return False
            skills_dir = inst / "skills"
            installed_skills = {p.name for p in skills_dir.iterdir() if p.name not in IGNORED_NAMES}
            if installed_skills != set(tlc_skills.keys()):
                return False
            for name, src_dir in tlc_skills.items():
                if not dir_trees_equal(src_dir, skills_dir / name):
                    return False
            return True
        except OSError:
            return False

    def _stage_and_swap(self, plugin_name: str, populate_fn) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        final_dir = self.cache_dir / plugin_name
        resolved_final = final_dir.resolve()
        if resolved_final == REPO or REPO in resolved_final.parents:
            raise Usage(f"{final_dir} resolves inside {REPO}, refusing")
        staging = Path(tempfile.mkdtemp(dir=str(self.cache_dir), prefix=f".{plugin_name}-stage-"))
        try:
            populate_fn(staging)
            if final_dir.exists() or final_dir.is_symlink():
                if final_dir.is_symlink() or final_dir.is_file():
                    final_dir.unlink()
                else:
                    shutil.rmtree(final_dir)
            shutil.move(str(staging), str(final_dir))
            return final_dir
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise

    def _agy_install(self, build_dir: Path, plugin_name: str) -> bool:
        code, out, err = run_cmd([self.agy, "plugin", "install", str(build_dir)], timeout=60)
        if code != 0:
            detail = (err or out).strip() or f"exit {code}"
            self.fail(f"agy plugin install {plugin_name}: {detail}")
            return False
        return True

    def _agy_toggle(self, plugin_name: str, enable: bool) -> bool:
        verb = "enable" if enable else "disable"
        self.emit(verb, plugin_name)
        if self.dry_run:
            return True
        code, out, err = run_cmd([self.agy, "plugin", verb, plugin_name], timeout=30)
        if code != 0:
            detail = (err or out).strip() or f"exit {code}"
            self.fail(f"agy plugin {verb} {plugin_name}: {detail}")
            return False
        return True

    def ensure_switcher_plugin(self, agy_map: dict[str, dict]) -> None:
        manifest_text, skill_text = render_switcher_files(self.plugins_dir)
        info = agy_map.get(SWITCHER_PLUGIN_NAME)
        matches = self._switcher_matches(manifest_text, skill_text) and info is not None
        enabled = bool(info and info.get("enabled"))

        if matches and enabled:
            self.emit("ok", f"{SWITCHER_PLUGIN_NAME} (enabled, 1 skill)")
            return

        if not matches:
            self.emit("write", SWITCHER_PLUGIN_NAME,
                      self.show(self.plugins_dir / SWITCHER_PLUGIN_NAME))
            if not self.dry_run:
                def populate(dst: Path):
                    (dst / "skills" / SWITCHER_SKILL_NAME).mkdir(parents=True)
                    (dst / "plugin.json").write_text(manifest_text, encoding="utf-8", newline="\n")
                    (dst / "skills" / SWITCHER_SKILL_NAME / "SKILL.md").write_text(
                        skill_text, encoding="utf-8", newline="\n"
                    )
                try:
                    build_dir = self._stage_and_swap(SWITCHER_PLUGIN_NAME, populate)
                except OSError as exc:
                    self.fail(f"build {SWITCHER_PLUGIN_NAME}: {exc}")
                    return
                if not self._agy_install(build_dir, SWITCHER_PLUGIN_NAME):
                    return
                # Re-read status: reinstalling an already-disabled plugin keeps it disabled
                post = self.query_agy_plugins_quiet()
                enabled = bool(post and post.get(SWITCHER_PLUGIN_NAME, {}).get("enabled"))
            else:
                # Newly installed plugin starts enabled; already-disabled plugin stays disabled
                enabled = (info is None) or bool(info.get("enabled"))

        if not enabled:
            self._agy_toggle(SWITCHER_PLUGIN_NAME, enable=True)

    def build_and_install_tlc(self, plan: Plan, agy_map: dict[str, dict],
                              desired_enabled: bool) -> None:
        assert plan.tlc_commit is not None
        manifest_text = render_tlc_manifest(plan.tlc_commit)
        info = agy_map.get(TLC_PLUGIN_NAME)
        matches = self._tlc_matches(manifest_text, plan.tlc_license, plan.tlc_skills) and info is not None
        currently_enabled = bool(info and info.get("enabled"))

        if matches and currently_enabled == desired_enabled:
            state_label = "enabled" if desired_enabled else "disabled"
            self.emit("ok", f"{TLC_PLUGIN_NAME} ({state_label}, {len(plan.tlc_skills)} skills, "
                            f"commit {plan.tlc_commit})")
            return

        if not matches:
            self.emit("write", TLC_PLUGIN_NAME, self.show(self.plugins_dir / TLC_PLUGIN_NAME))
            if not self.dry_run:
                def populate(dst: Path):
                    (dst / "skills").mkdir(parents=True)
                    (dst / "plugin.json").write_text(manifest_text, encoding="utf-8", newline="\n")
                    if plan.tlc_license is not None and plan.tlc_license.is_file():
                        shutil.copy2(plan.tlc_license, dst / "LICENSE")
                    for name, src_dir in sorted(plan.tlc_skills.items()):
                        shutil.copytree(src_dir, dst / "skills" / name, symlinks=False)
                try:
                    build_dir = self._stage_and_swap(TLC_PLUGIN_NAME, populate)
                except OSError as exc:
                    self.fail(f"build {TLC_PLUGIN_NAME}: {exc}")
                    return
                if not self._agy_install(build_dir, TLC_PLUGIN_NAME):
                    return
                post = self.query_agy_plugins_quiet()
                currently_enabled = bool(post and post.get(TLC_PLUGIN_NAME, {}).get("enabled"))
            else:
                # Fresh install starts enabled; reinstall of existing plugin keeps its state
                currently_enabled = True if info is None else bool(info.get("enabled"))

        if currently_enabled != desired_enabled:
            self._agy_toggle(TLC_PLUGIN_NAME, enable=desired_enabled)

    # ---------- state writing ----------

    def write_state(self, new_state: dict) -> None:
        old = self.state_on_disk
        if old is not None and all(old.get(k) == v for k, v in new_state.items() if k != "changed"):
            self.emit("ok", self.show(self.state_path))
            return
        to_write = dict(new_state)
        to_write["changed"] = datetime.now().isoformat(timespec="seconds")
        self.emit("write", self.show(self.state_path))
        if self.dry_run:
            return
        try:
            write_text_atomic(self.state_path, dump_json(to_write), 0o600)
        except OSError as exc:
            self.fail(f"{self.state_path}: {exc}")

    # ---------- use ----------

    def use(self, plan: Plan) -> int:
        agy_map = self.query_agy_plugins()
        _, _, own_toggleable = self.discover_plugins()
        own_names = [name for name, _ in own_toggleable]
        prev_disabled = set(self.state.get("disabled_plugins") or [])

        for action, text in plan.warnings:
            self.emit(action, text)

        # 1. Switcher plugin (always installed & enabled)
        self.ensure_switcher_plugin(agy_map)

        # 2. TLC plugin
        tlc_installed = TLC_PLUGIN_NAME in agy_map or (self.plugins_dir / TLC_PLUGIN_NAME / "plugin.json").is_file()
        if plan.pack in TLC_PACKS:
            self.build_and_install_tlc(plan, agy_map, desired_enabled=True)
            tlc_installed_after = True
        else:
            info = agy_map.get(TLC_PLUGIN_NAME)
            if info is None:
                self.emit("ok", f"{TLC_PLUGIN_NAME} (not installed)")
            elif info.get("enabled"):
                self._agy_toggle(TLC_PLUGIN_NAME, enable=False)
            else:
                self.emit("ok", f"{TLC_PLUGIN_NAME} (disabled)")
            tlc_installed_after = tlc_installed

        # 3. Your own toggleable plugins (Core + companions; never third-party, never agy-skillpack)
        new_disabled_own: list[str] = []
        enabled_own: list[str] = []
        if plan.pack == "tlc":
            for name in own_names:
                info = agy_map.get(name)
                is_enabled = bool(info and info.get("enabled"))
                if is_enabled:
                    if self._agy_toggle(name, enable=False):
                        new_disabled_own.append(name)
                elif name in prev_disabled:
                    self.emit("ok", f"{name} (disabled)")
                    new_disabled_own.append(name)
                else:
                    self.emit("ok", f"{name} (left disabled)")
        else:
            for name in own_names:
                info = agy_map.get(name)
                is_enabled = bool(info and info.get("enabled"))
                if name in prev_disabled and not is_enabled:
                    if self._agy_toggle(name, enable=True):
                        enabled_own.append(name)
                elif is_enabled:
                    self.emit("ok", f"{name} (enabled)")
                    enabled_own.append(name)
                else:
                    self.emit("ok", f"{name} (left disabled)")

        if self.errors:
            print("error  partial switch; fix the error above and run the same command again",
                  file=sys.stderr, flush=True)
            return 1

        if plan.pack == "tlc":
            new_disabled = sorted(new_disabled_own)
            new_commit = plan.tlc_commit
        elif plan.pack == "both":
            new_disabled = []
            new_commit = plan.tlc_commit
        else:
            new_disabled = [TLC_PLUGIN_NAME] if tlc_installed_after else []
            new_commit = self.state.get("tlc_commit") if tlc_installed_after else None

        new_state = {
            "pack": plan.pack,
            "changed": self.state.get("changed"),
            "tlc_commit": new_commit,
            "tlc_clone": str(plan.tlc_clone) if plan.tlc_clone else self.state.get("tlc_clone"),
            "disabled_plugins": new_disabled,
        }
        self.write_state(new_state)
        if self.errors:
            print("error  partial switch; fix the error above and run the same command again",
                  file=sys.stderr, flush=True)
            return 1

        # Summary lines
        if plan.pack == "mine":
            own_desc = ", ".join(enabled_own) if enabled_own else "none"
            self.emit("pack", f"mine: your plugins on ({own_desc}, {len(plan.own_skills)} skills), "
                              f"{TLC_PLUGIN_NAME} off, {SWITCHER_PLUGIN_NAME} on")
            self.emit("note",
                      "skills, subagents and rules switch on the next turn in open Antigravity sessions "
                      "(run /skills reload in the CLI TUI if needed); restart sessions so hooks match too")
        elif plan.pack == "tlc":
            dis_desc = ", ".join(new_disabled_own) if new_disabled_own else "none"
            self.emit("pack", f"tlc: {TLC_PLUGIN_NAME} on ({len(plan.tlc_skills)} skills, "
                              f"commit {plan.tlc_commit}), {SWITCHER_PLUGIN_NAME} on; "
                              f"your plugins off ({dis_desc})")
            self.emit("note",
                      "in tlc mode your plugins' rules and hooks (e.g. obsidian-mcp-start, vault-reminder, "
                      "pre-clasp-push) are off; skills, subagents and rules switch on the next turn "
                      "(run /skills reload in the CLI TUI if needed), restart sessions so hooks match too")
        else:
            own_desc = ", ".join(enabled_own) if enabled_own else "none"
            self.emit("pack", f"both: your plugins on ({own_desc}, {len(plan.own_skills)} skills) + "
                              f"{TLC_PLUGIN_NAME} on ({len(plan.tlc_skills)} skills, "
                              f"commit {plan.tlc_commit}) + {SWITCHER_PLUGIN_NAME} on")
            self.emit("note",
                      "skills, subagents and rules switch on the next turn in open Antigravity sessions "
                      "(run /skills reload in the CLI TUI if needed); restart sessions so hooks match too")
        return 0

    # ---------- status ----------

    def status_git(self, clone: Path | None):
        if clone is None:
            self.emit("skip", "TLC clone", "not found (pass --tlc-clone or clone into ~/Workspace/pessoal/tlc-agent-skills)")
            return None
        if not clone.is_dir():
            self.emit("warn", f"TLC clone not found: {clone}")
            return None
        code, out = run_git(clone, "log", "-1", "--format=%h %cs")
        if code != 0:
            self.emit("warn", f"TLC clone {clone}: {out}")
            return None
        self.emit("git", f"TLC clone {self.show(clone)}: HEAD {out}")
        short_head = out.split()[0] if out.split() else None
        code, dirty = run_git(clone, "status", "--porcelain")
        if code == 0 and dirty:
            self.emit("warn", "TLC clone has local changes")
        return short_head

    def status(self) -> int:
        pack = self.state["pack"]
        if self.state_on_disk is None:
            self.emit("pack", "mine (no state file)")
        else:
            commit_part = f", tlc commit {self.state['tlc_commit']}" if self.state.get("tlc_commit") else ""
            self.emit("pack", f"{pack} (changed {self.state['changed']}{commit_part})")

        clone, _ = detect_tlc_clone(self.cli_clone, self.state, self.home)
        clone_head = self.status_git(clone)

        installed, own_set, own_toggleable = self.discover_plugins()
        agy_map = self.query_agy_plugins_quiet()

        def fmt_state(name: str) -> str:
            if agy_map is None:
                return "unknown"
            info = agy_map.get(name)
            if info is None:
                return "not installed"
            return "enabled" if info.get("enabled") else "disabled"

        own_parts = [f"{name}={fmt_state(name)}" for name, _ in own_toggleable]
        self.emit("plugins", "yours: " + (", ".join(own_parts) if own_parts else "none"))

        tlc_info = agy_map.get(TLC_PLUGIN_NAME) if agy_map else None
        if tlc_info is not None:
            tlc_ver = tlc_info.get("version", "?")
            tlc_count = len(tlc_info.get("skills", []))
            self.emit("plugins", f"{TLC_PLUGIN_NAME}: {'enabled' if tlc_info.get('enabled') else 'disabled'} "
                                 f"(version {tlc_ver}, {tlc_count} skills)")
        else:
            self.emit("plugins", f"{TLC_PLUGIN_NAME}: not installed")

        sw_info = agy_map.get(SWITCHER_PLUGIN_NAME) if agy_map else None
        if sw_info is not None:
            self.emit("plugins", f"{SWITCHER_PLUGIN_NAME}: {'enabled' if sw_info.get('enabled') else 'disabled'} "
                                 f"(version {sw_info.get('version', '?')})")
        else:
            self.emit("plugins", f"{SWITCHER_PLUGIN_NAME}: not installed")

        third_party = [
            name for name, _ in installed
            if name not in own_set and name != TLC_PLUGIN_NAME
        ]
        if third_party:
            self.emit("plugins", f"third-party (untouched): {len(third_party)} installed")

        # Drift warnings
        if agy_map is not None:
            expected_tlc_on = pack in TLC_PACKS
            if expected_tlc_on and (tlc_info is None or not tlc_info.get("enabled")):
                self.emit("warn", f"pack {pack} expects {TLC_PLUGIN_NAME} enabled")
            elif not expected_tlc_on and tlc_info is not None and tlc_info.get("enabled"):
                self.emit("warn", f"pack {pack} expects {TLC_PLUGIN_NAME} disabled")

            if self.state_on_disk is not None and (sw_info is None or not sw_info.get("enabled")):
                self.emit("warn", f"{SWITCHER_PLUGIN_NAME} should be installed and enabled")

            prev_disabled = set(self.state.get("disabled_plugins") or [])
            for name, _ in own_toggleable:
                info = agy_map.get(name)
                if info is None:
                    continue
                is_on = bool(info.get("enabled"))
                if pack == "tlc" and is_on:
                    self.emit("warn", f"pack tlc expects {name} disabled, but it is enabled")
                elif pack in ("mine", "both") and not is_on and name in prev_disabled:
                    self.emit("warn", f"pack {pack} expects {name} enabled, but it is disabled")

            if tlc_info is not None:
                inst_commit = extract_version_commit(tlc_info.get("version"))
                state_commit = self.state.get("tlc_commit")
                if state_commit and inst_commit != state_commit:
                    self.emit("warn", f"{TLC_PLUGIN_NAME} version ({tlc_info.get('version')}) "
                                      f"differs from state tlc_commit ({state_commit})")
                if clone_head and inst_commit and inst_commit != clone_head:
                    self.emit("warn", f"{TLC_PLUGIN_NAME} commit ({inst_commit}) differs from "
                                      f"TLC clone HEAD ({clone_head})")

        # Standalone skills in ~/.agents/skills (loaded by Antigravity in every pack; read-only)
        standalone = discover_standalone_skills(self.home)
        if standalone:
            preview = ", ".join(standalone[:8])
            if len(standalone) > 8:
                preview += f" (+{len(standalone) - 8})"
            self.emit("note", f"~/.agents/skills: {len(standalone)} standalone skill(s) "
                              f"stay visible in every pack ({preview})")
        else:
            self.emit("note", "~/.agents/skills: 0 standalone skills (always visible in every pack when present)")
        return 0


# ---------- commands ----------

def run_use(pack: str, dry_run: bool, cli_clone) -> int:
    switcher = Switcher(dry_run, cli_clone=cli_clone)
    switcher.load_state()
    plan = switcher.build_plan(pack, with_commit=True)
    return switcher.use(plan)


def run_status(cli_clone) -> int:
    switcher = Switcher(True, cli_clone=cli_clone)
    switcher.load_state()
    return switcher.status()


def run_list(selected: list[str], cli_clone) -> int:
    switcher = Switcher(True, cli_clone=cli_clone)
    switcher.load_state()
    plans = [switcher.build_plan(pack) for pack in selected]  # validate all before printing
    sw_skill_path = switcher.plugins_dir / SWITCHER_PLUGIN_NAME / "skills" / SWITCHER_SKILL_NAME
    if not sw_skill_path.is_dir():
        sw_skill_path = switcher.cache_dir / SWITCHER_PLUGIN_NAME / "skills" / SWITCHER_SKILL_NAME

    for plan in plans:
        for action, text in plan.warnings:
            print(f"{action:<7} {plan.pack}: {text}", flush=True)
        entries: dict[str, Path] = {}
        if plan.pack == "mine":
            entries.update(plan.own_skills)
            entries[SWITCHER_SKILL_NAME] = sw_skill_path
        elif plan.pack == "tlc":
            entries.update(plan.tlc_skills)
            entries[SWITCHER_SKILL_NAME] = sw_skill_path
        else:
            entries.update(plan.own_skills)
            entries.update(plan.tlc_skills)
            entries[SWITCHER_SKILL_NAME] = sw_skill_path
        for name, source in sorted(entries.items()):
            print(f"{plan.pack:<4}  {name}  {source}", flush=True)
    return 0


def changed_skill_names(diff_output: str) -> list[str]:
    names: list[str] = []
    for path in diff_output.split("\0"):
        parts = path.split("/")
        # packages/skills-catalog/skills/<category>/<name>/<file...>
        if len(parts) >= 6 and parts[4] not in names:
            names.append(parts[4])
    return sorted(names)


def run_update(apply: bool, cli_clone) -> int:
    switcher = Switcher(False, cli_clone=cli_clone)
    switcher.load_state()
    clone = require_tlc_clone(cli_clone, switcher.state, switcher.home)

    steps = (("status", "--porcelain"), ("fetch", "--quiet"), ("rev-parse", "--short", "@{u}"))
    for step in steps:
        code, out = run_git(clone, *step)
        if code != 0:
            hint = " (no upstream branch configured?)" if step[0] == "rev-parse" else ""
            switcher.fail(f"git {step[0]} in {clone}: {out}{hint}")
            return 1
        if step[0] == "status" and out:
            switcher.fail(f"{clone} has local changes; commit or discard them first")
            return 1

    code, out = run_git(clone, "log", "--oneline", "HEAD..@{u}")
    if code != 0:
        switcher.fail(f"git log in {clone}: {out}")
        return 1
    commits = out.splitlines()

    if not commits:
        switcher.emit("ok", "TLC clone is up to date")
        if not apply:
            return 0
        # Even if clone is up to date, rebuild tlc-agy-pack if installed copy is stale
        agy_map = switcher.query_agy_plugins()
        tlc_info = agy_map.get(TLC_PLUGIN_NAME)
        code_h, head_sha = run_git(clone, "rev-parse", "--short", "HEAD")
        if code_h != 0:
            switcher.fail(f"git rev-parse HEAD in {clone}: {head_sha}")
            return 1
        if tlc_info is not None and extract_version_commit(tlc_info.get("version")) == head_sha:
            plan_check = switcher.build_plan(
                "both" if switcher.state["pack"] == "both" else "tlc", with_commit=True
            )
            manifest_text = render_tlc_manifest(plan_check.tlc_commit)
            if switcher._tlc_matches(manifest_text, plan_check.tlc_license, plan_check.tlc_skills):
                switcher.emit("ok", f"{TLC_PLUGIN_NAME} already matches commit {head_sha}")
                return 0
        return _reinstall_tlc_preserving_state(switcher, clone)

    switcher.emit("git", f"{len(commits)} new commit(s)")
    for line in commits:
        switcher.emit("git", f"  {line}")

    code, out = run_git(clone, "diff", "--name-only", "-z", "HEAD", "@{u}", "--", str(CATALOG_REL))
    if code != 0:
        switcher.fail(f"git diff in {clone}: {out}")
        return 1
    listed = read_tlc_list() if tlc_list_path().is_file() else []
    for name in changed_skill_names(out):
        mark = " (in your list)" if "*" in listed or name in listed else ""
        switcher.emit("git", f"  changed skill {name}{mark}")

    if not apply:
        switcher.emit("note", 'run "agy-skillpack update tlc --apply" to fast-forward and rebuild tlc-agy-pack')
        return 0

    # Validate list and active plan BEFORE moving the clone so exit 2 means nothing changed
    pack = switcher.state["pack"]
    read_tlc_list()
    if pack in TLC_PACKS:
        switcher.build_plan(pack)

    code, out = run_git(clone, "merge", "--ff-only", "@{u}")
    if code != 0:
        switcher.fail(f"git merge --ff-only in {clone}: {out}")
        return 1
    code, head = run_git(clone, "rev-parse", "--short", "HEAD")
    switcher.emit("git", f"fast-forwarded to {head if code == 0 else 'upstream'}")
    return _reinstall_tlc_preserving_state(switcher, clone)


def _reinstall_tlc_preserving_state(switcher: Switcher, clone: Path) -> int:
    pack = switcher.state["pack"]
    agy_map = switcher.query_agy_plugins()
    tlc_info = agy_map.get(TLC_PLUGIN_NAME)
    was_enabled = bool(tlc_info.get("enabled")) if tlc_info is not None else (pack in TLC_PACKS)

    plan_kind = "both" if pack == "both" else "tlc"
    plan = switcher.build_plan(plan_kind, with_commit=True)
    for action, text in plan.warnings:
        switcher.emit(action, text)

    switcher.build_and_install_tlc(plan, agy_map, desired_enabled=was_enabled)
    if switcher.errors:
        return 1

    disabled = list(switcher.state.get("disabled_plugins") or [])
    if not was_enabled and pack == "mine" and TLC_PLUGIN_NAME not in disabled:
        disabled = sorted(set(disabled) | {TLC_PLUGIN_NAME})

    new_state = {
        "pack": pack,
        "changed": switcher.state.get("changed"),
        "tlc_commit": plan.tlc_commit,
        "tlc_clone": str(clone),
        "disabled_plugins": disabled,
    }
    switcher.write_state(new_state)
    if switcher.errors:
        return 1

    state_word = "enabled" if was_enabled else "disabled"
    switcher.emit("pack", f"{pack}: {TLC_PLUGIN_NAME} rebuilt at commit {plan.tlc_commit} "
                          f"({len(plan.tlc_skills)} skills, kept {state_word})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--tlc-clone", default=argparse.SUPPRESS, metavar="PATH",
                        help="path to the Tech Leads Club agent-skills clone")

    parser = argparse.ArgumentParser(
        prog="agy-skillpack",
        parents=[common],
        description="Switch the active Antigravity skill pack (mine, tlc or both). "
                    "`agy-skillpack <pack>` is shorthand for `agy-skillpack use <pack>`; "
                    "no arguments = status.",
    )
    sub = parser.add_subparsers(dest="command", metavar="{use,status,list,update}")

    use = sub.add_parser("use", parents=[common], help="switch to a pack")
    use.add_argument("pack", choices=PACKS)
    use.add_argument("--dry-run", action="store_true", help="print the actions, change nothing")

    sub.add_parser("status", parents=[common],
                   help="show the active pack and plugin state (changes nothing)")

    listing = sub.add_parser("list", parents=[common],
                             help="list the skills of a pack (default: all packs)")
    listing.add_argument("pack", nargs="?", choices=PACKS)

    update = sub.add_parser("update", parents=[common],
                            help="show or apply upstream commits of the TLC clone")
    update.add_argument("target", choices=("tlc",))
    update.add_argument("--apply", action="store_true",
                        help="fast-forward the clone, rebuild and reinstall tlc-agy-pack")
    return parser


def main(argv=None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    # Support shorthand `agy-skillpack mine|tlc|both [...]` even if --tlc-clone comes before pack
    first_pos = None
    i = 0
    while i < len(raw):
        tok = raw[i]
        if tok == "--tlc-clone":
            i += 2
            continue
        if tok.startswith("--tlc-clone="):
            i += 1
            continue
        if not tok.startswith("-"):
            first_pos = i
            break
        i += 1
    if first_pos is not None and raw[first_pos] in PACKS:
        raw.insert(first_pos, "use")

    args = build_parser().parse_args(raw)
    tlc_clone = getattr(args, "tlc_clone", None)
    try:
        if args.command == "use":
            return run_use(args.pack, args.dry_run, tlc_clone)
        if args.command == "list":
            return run_list([args.pack] if args.pack else list(PACKS), tlc_clone)
        if args.command == "update":
            return run_update(args.apply, tlc_clone)
        return run_status(tlc_clone)
    except Usage as exc:
        print(f"error  {exc}", file=sys.stderr, flush=True)
        return 2
    except ActionError as exc:
        print(f"error  {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
