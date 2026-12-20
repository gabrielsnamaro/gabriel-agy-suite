#!/usr/bin/env python3
"""Unit and integration tests for tools/agy-skillpack/skillpack.py and doctor.py integration.

Uses SKILLPACK_HOME (and HOME for doctor subprocesses), a fake `agy` CLI backed by a temp home,
and real local git repositories for the TLC clone + upstream. Never touches the real user home.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILLPACK_PY = REPO / "tools" / "agy-skillpack" / "skillpack.py"
DOCTOR_PY = REPO / "skills" / "doctor" / "scripts" / "doctor.py"

FAKE_AGY_SCRIPT = r'''#!/usr/bin/env python3
"""Minimal fake `agy` CLI implementing plugin list/install/enable/disable/validate."""
import json
import os
import re
import shutil
import sys
from pathlib import Path

home = Path(os.environ.get("FAKE_AGY_HOME") or os.environ.get("SKILLPACK_HOME") or os.path.expanduser("~"))
cfg_dir = home / ".gemini" / "config"
plugins_dir = cfg_dir / "plugins"
cfg_path = cfg_dir / "config.json"
log_path = os.environ.get("FAKE_AGY_LOG")
fail_on = os.environ.get("FAKE_AGY_FAIL_ON", "")

if log_path:
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(" ".join(sys.argv[1:]) + "\n")

def load_cfg():
    if cfg_path.is_file():
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    return {"plugins": {}}

def save_cfg(data):
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

def list_plugins():
    cfg = load_cfg()
    pmap = cfg.get("plugins", {})
    out = []
    if plugins_dir.is_dir():
        for entry in sorted(plugins_dir.iterdir()):
            pj = entry / "plugin.json"
            if not (entry.is_dir() and pj.is_file()):
                continue
            meta = json.loads(pj.read_text(encoding="utf-8"))
            name = meta.get("name", entry.name)
            enabled = pmap.get(name, {}).get("enabled", not meta.get("disabled", False))
            skills = []
            sdir = entry / "skills"
            if sdir.is_dir():
                for sk in sorted(sdir.iterdir()):
                    smd = sk / "SKILL.md"
                    if sk.is_dir() and smd.is_file():
                        txt = smd.read_text(encoding="utf-8", errors="replace")
                        m = re.search(r"^name:\s*(\S+)", txt, re.M)
                        skills.append(m.group(1) if m else sk.name)
            agents = []
            adir = entry / "agents"
            if adir.is_dir():
                agents = sorted(p.stem for p in adir.glob("*.md"))
            out.append({
                "name": name,
                "enabled": bool(enabled),
                "version": meta.get("version", "0.0.0"),
                "source": "antigravity",
                "path": str(entry),
                "skills": skills,
                "agents": agents,
            })
    return out

args = sys.argv[1:]
if len(args) < 2 or args[0] != "plugin":
    sys.exit(2)

sub = args[1]
if fail_on and " ".join(args[:3]) == fail_on:
    print(f"simulated failure on {fail_on}", file=sys.stderr)
    sys.exit(1)

if sub == "list":
    data = list_plugins()
    if "--json" in args:
        print(json.dumps(data))
    else:
        for p in data:
            print(f"- {p['name']} ({'enabled' if p['enabled'] else 'disabled'}, {p['version']})")
    sys.exit(0)

if sub == "install":
    src = Path(args[2]).resolve()
    meta = json.loads((src / "plugin.json").read_text(encoding="utf-8"))
    name = meta["name"]
    dst = plugins_dir / name
    plugins_dir.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git"))
    # Match real agy: reinstalling preserves existing config.json enabled/disabled entry;
    # fresh install starts enabled.
    sys.exit(0)

if sub in ("enable", "disable"):
    name = args[2]
    cfg = load_cfg()
    cfg.setdefault("plugins", {})[name] = {"enabled": sub == "enable"}
    save_cfg(cfg)
    sys.exit(0)

if sub == "validate":
    target = Path(args[2])
    if (target / "plugin.json").is_file():
        print("Validation passed")
        sys.exit(0)
    print("missing plugin.json", file=sys.stderr)
    sys.exit(1)

sys.exit(2)
'''


def git(cwd: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    res = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env)
    if res.returncode != 0:
        raise AssertionError(f"git {args} failed: {res.stderr or res.stdout}")
    return res.stdout.strip()


def make_plugin(dest: Path, name: str, author: str, repo_url: str,
                skills: list[tuple[str, str]] | None = None,
                version: str = "1.0.0", extra_files: dict[str, str] | None = None) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "plugin.json").write_text(json.dumps({
        "name": name,
        "version": version,
        "description": f"Test plugin {name}",
        "author": {"name": author},
        "repository": repo_url,
    }, indent=2) + "\n", encoding="utf-8")
    for folder, fm_name in (skills or []):
        sdir = dest / "skills" / folder
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "SKILL.md").write_text(
            f"---\nname: {fm_name}\ndescription: Skill {fm_name}.\n---\n# {fm_name}\n",
            encoding="utf-8",
        )
    for rel, content in (extra_files or {}).items():
        fpath = dest / rel
        fpath.parent.mkdir(parents=True, exist_ok=True)
        fpath.write_text(content, encoding="utf-8")
    return dest


class SkillpackTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-skillpack-test-"))
        self.home = self.tmp / "home"
        self.plugins_dir = self.home / ".gemini" / "config" / "plugins"
        self.plugins_dir.mkdir(parents=True)

        # Fake agy binary
        self.fake_agy = self.tmp / "agy"
        self.fake_agy.write_text(FAKE_AGY_SCRIPT, encoding="utf-8")
        os.chmod(self.fake_agy, 0o755)
        self.agy_log = self.tmp / "agy.log"

        # Install Core, a companion own plugin, a manually-disabled own plugin, and a third-party plugin
        make_plugin(
            self.plugins_dir / "gabriel-agy-suite",
            "gabriel-agy-suite",
            "Gabriel Amaro",
            "https://github.com/gabrielsnamaro/gabriel-agy-suite",
            skills=[("doctor", "doctor"), ("planejar", "planejar")],
            version="3.2.0",
            extra_files={
                "shared/regras.md": "# Regras\n",
                "tools/agy-skillpack/skillpack.py": "#!/usr/bin/env python3\n",
            },
        )
        make_plugin(
            self.plugins_dir / "smart-agy-suite",
            "smart-agy-suite",
            "Gabriel Amaro",
            "https://github.com/gabrielsnamaro/smart-agy-suite",
            skills=[("appsscript", "appsscript")],
            version="1.0.0",
        )
        make_plugin(
            self.plugins_dir / "manual-off-own",
            "manual-off-own",
            "Gabriel Amaro",
            "https://github.com/gabrielsnamaro/manual-off-own",
            skills=[("dormant-skill", "dormant-skill")],
            version="1.0.0",
        )
        make_plugin(
            self.plugins_dir / "google-cloud-plugin",
            "google-cloud-plugin",
            "Google",
            "https://github.com/google/google-cloud-plugin",
            skills=[("gcloud-helper", "gcloud-helper")],
            version="2.0.0",
        )
        # Pre-disable manual-off-own in config.json (simulating a plugin the user disabled manually)
        cfg_dir = self.home / ".gemini" / "config"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "config.json").write_text(json.dumps({
            "plugins": {
                "manual-off-own": {"enabled": False},
                "google-cloud-plugin": {"enabled": True},
            }
        }, indent=2) + "\n", encoding="utf-8")

        # Create a real bare upstream + local TLC clone under SKILLPACK_HOME/Workspace/pessoal/tlc-agent-skills
        self.upstream = self.tmp / "tlc-upstream.git"
        self.upstream.mkdir()
        git(self.upstream, "init", "--bare", "-b", "main")
        seed = self.tmp / "tlc-seed"
        seed.mkdir()
        git(seed, "init")
        git(seed, "checkout", "-b", "main")
        (seed / "LICENSE").write_text("MIT License\nCopyright Tech Leads Club\n", encoding="utf-8")
        self._add_tlc_skill(seed, "(decision-making)", "the-fool", "the-fool", "Challenge assumptions.")
        self._add_tlc_skill(seed, "(development)", "tlc-plan", "tlc-plan", "Plan software work.")
        self._add_tlc_skill(
            seed, "(writing)", "create-technical-design-doc",
            "technical-design-doc-creator", "Write TDDs.",
            extra_fm="license: MIT\nmetadata:\n  author: TLC\n",
        )
        self._add_tlc_skill(seed, "(other)", "unlisted-skill", "unlisted-skill", "Not in list.")
        git(seed, "add", ".")
        git(seed, "commit", "-m", "initial tlc catalog")
        git(seed, "remote", "add", "origin", str(self.upstream))
        git(seed, "push", "-u", "origin", "main")
        self.tlc_seed = seed

        self.tlc_clone = self.home / "Workspace" / "pessoal" / "tlc-agent-skills"
        self.tlc_clone.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", str(self.upstream), str(self.tlc_clone)],
                       check=True, capture_output=True, text=True)
        self.tlc_head = git(self.tlc_clone, "rev-parse", "--short", "HEAD")

        # Custom tlc.txt for tests
        self.tlc_list = self.tmp / "tlc.txt"
        self.tlc_list.write_text(
            "# test list\nthe-fool\ntlc-plan  # inline comment\ncreate-technical-design-doc\n",
            encoding="utf-8",
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _add_tlc_skill(repo: Path, category: str, folder: str, fm_name: str,
                       desc: str, extra_fm: str = "") -> None:
        sdir = repo / "packages" / "skills-catalog" / "skills" / category / folder
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "SKILL.md").write_text(
            f"---\nname: {fm_name}\ndescription: {desc}\n{extra_fm}---\n# {fm_name}\nBody for {folder}.\n",
            encoding="utf-8",
        )

    def run_sp(self, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        env = {
            **os.environ,
            "SKILLPACK_HOME": str(self.home),
            "AGY_BIN": str(self.fake_agy),
            "AGY_SKILLPACK_TLC_LIST": str(self.tlc_list),
            "FAKE_AGY_HOME": str(self.home),
            "FAKE_AGY_LOG": str(self.agy_log),
        }
        env.pop("AGY_SKILLPACK_TLC_CLONE", None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(SKILLPACK_PY), *args],
            capture_output=True, text=True, env=env,
        )

    def plugin_states(self) -> dict[str, bool]:
        res = subprocess.run(
            [str(self.fake_agy), "plugin", "list", "--json"],
            capture_output=True, text=True, check=True,
            env={**os.environ, "FAKE_AGY_HOME": str(self.home)},
        )
        return {p["name"]: p["enabled"] for p in json.loads(res.stdout)}

    def state_file(self) -> Path:
        return self.home / ".gemini" / "skillpack.json"

    def read_state(self) -> dict:
        return json.loads(self.state_file().read_text(encoding="utf-8"))

    def clear_log(self):
        self.agy_log.unlink(missing_ok=True)

    def log_lines(self) -> list[str]:
        if not self.agy_log.is_file():
            return []
        return self.agy_log.read_text(encoding="utf-8").splitlines()


class TestSkillpack(SkillpackTestBase):
    def test_status_default_and_standalone_skills_readonly(self):
        standalone = self.home / ".agents" / "skills" / "codex-helper"
        standalone.mkdir(parents=True)
        (standalone / "SKILL.md").write_text("---\nname: codex-helper\ndescription: x\n---\n", encoding="utf-8")

        res = self.run_sp()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("pack    mine (no state file)", res.stdout)
        self.assertIn("codex-helper", res.stdout)
        self.assertIn("third-party (untouched): 1 installed", res.stdout)
        self.assertTrue((standalone / "SKILL.md").is_file())
        self.assertFalse(self.state_file().exists())

    def test_corrupt_state_exits_2_for_status_and_use(self):
        self.state_file().write_text("{not valid json", encoding="utf-8")
        for args in (("status",), ("use", "mine"), ("use", "tlc")):
            res = self.run_sp(*args)
            self.assertEqual(res.returncode, 2, f"args={args} out={res.stdout} err={res.stderr}")
            self.assertIn("error", res.stderr)

    def test_dry_run_changes_nothing(self):
        self.clear_log()
        res = self.run_sp("use", "tlc", "--dry-run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("write   agy-skillpack", res.stdout)
        self.assertIn("write   tlc-agy-pack", res.stdout)
        self.assertIn("disable gabriel-agy-suite", res.stdout)
        self.assertIn("disable smart-agy-suite", res.stdout)
        self.assertFalse(self.state_file().exists())
        self.assertFalse((self.home / ".cache" / "agy-skillpack").exists())
        self.assertFalse((self.plugins_dir / "tlc-agy-pack").exists())
        self.assertFalse((self.plugins_dir / "agy-skillpack").exists())
        # Only `plugin list --json` was called, no install/enable/disable
        self.assertTrue(all(l.startswith("plugin list") for l in self.log_lines()))

    def test_full_switch_cycle_and_idempotency(self):
        # 1. Switch to tlc
        r1 = self.run_sp("use", "tlc")
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertIn("in tlc mode your plugins' rules and hooks", r1.stdout)
        states = self.plugin_states()
        self.assertFalse(states["gabriel-agy-suite"])
        self.assertFalse(states["smart-agy-suite"])
        self.assertFalse(states["manual-off-own"])
        self.assertTrue(states["google-cloud-plugin"])   # third-party untouched
        self.assertTrue(states["tlc-agy-pack"])
        self.assertTrue(states["agy-skillpack"])

        # Verify generated plugins structure & LICENSE & third-party metadata
        tlc_meta = json.loads((self.plugins_dir / "tlc-agy-pack" / "plugin.json").read_text())
        self.assertEqual(tlc_meta["author"]["name"], "Tech Leads Club")
        self.assertEqual(tlc_meta["repository"], "https://github.com/tech-leads-club/agent-skills")
        self.assertEqual(tlc_meta["version"], f"0.1.0+{self.tlc_head}")
        self.assertTrue((self.plugins_dir / "tlc-agy-pack" / "LICENSE").is_file())
        sw_meta = json.loads((self.plugins_dir / "agy-skillpack" / "plugin.json").read_text())
        self.assertEqual(sw_meta["author"]["name"], "Gabriel Amaro")

        st = self.read_state()
        self.assertEqual(st["pack"], "tlc")
        self.assertEqual(st["tlc_commit"], self.tlc_head)
        self.assertEqual(st["disabled_plugins"], ["gabriel-agy-suite", "smart-agy-suite"])

        # Second run of `use tlc`: ONLY ok action lines (+ pack, note), no mutating agy calls
        self.clear_log()
        r1b = self.run_sp("tlc")  # also tests shorthand
        self.assertEqual(r1b.returncode, 0, r1b.stderr)
        action_verbs = [line.split()[0] for line in r1b.stdout.splitlines() if line.strip()]
        self.assertTrue(all(v in ("ok", "pack", "note") for v in action_verbs), r1b.stdout)
        self.assertTrue(all(l.startswith("plugin list") for l in self.log_lines()))
        self.assertEqual(self.read_state()["changed"], st["changed"])

        # 2. Switch to both: re-enables only tool-disabled plugins (NOT manual-off-own!)
        r2 = self.run_sp("use", "both")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        states = self.plugin_states()
        self.assertTrue(states["gabriel-agy-suite"])
        self.assertTrue(states["smart-agy-suite"])
        self.assertFalse(states["manual-off-own"])
        self.assertTrue(states["google-cloud-plugin"])
        self.assertTrue(states["tlc-agy-pack"])
        self.assertTrue(states["agy-skillpack"])
        self.assertEqual(self.read_state()["disabled_plugins"], [])

        # Second run of `use both`: ONLY ok lines (+ pack, note)
        self.clear_log()
        r2b = self.run_sp("both")
        self.assertEqual(r2b.returncode, 0, r2b.stderr)
        verbs2 = [line.split()[0] for line in r2b.stdout.splitlines() if line.strip()]
        self.assertTrue(all(v in ("ok", "pack", "note") for v in verbs2), r2b.stdout)
        self.assertTrue(all(l.startswith("plugin list") for l in self.log_lines()))

        # 3. Switch to mine: disables tlc-agy-pack, keeps own plugins on & manual-off-own off
        r3 = self.run_sp("use", "mine")
        self.assertEqual(r3.returncode, 0, r3.stderr)
        states = self.plugin_states()
        self.assertTrue(states["gabriel-agy-suite"])
        self.assertTrue(states["smart-agy-suite"])
        self.assertFalse(states["manual-off-own"])
        self.assertTrue(states["google-cloud-plugin"])
        self.assertFalse(states["tlc-agy-pack"])
        self.assertTrue(states["agy-skillpack"])
        self.assertEqual(self.read_state()["disabled_plugins"], ["tlc-agy-pack"])

        # Second run of `use mine`: ONLY ok lines (+ pack, note)
        self.clear_log()
        r3b = self.run_sp("mine")
        self.assertEqual(r3b.returncode, 0, r3b.stderr)
        verbs3 = [line.split()[0] for line in r3b.stdout.splitlines() if line.strip()]
        self.assertTrue(all(v in ("ok", "pack", "note") for v in verbs3), r3b.stdout)
        self.assertTrue(all(l.startswith("plugin list") for l in self.log_lines()))

    def test_mine_works_without_tlc_clone(self):
        r = self.run_sp("use", "tlc")
        self.assertEqual(r.returncode, 0, r.stderr)
        shutil.rmtree(self.tlc_clone)
        r_back = self.run_sp("use", "mine")
        self.assertEqual(r_back.returncode, 0, r_back.stderr)
        self.assertTrue(self.plugin_states()["gabriel-agy-suite"])
        self.assertFalse(self.plugin_states()["tlc-agy-pack"])

    def test_collision_folder_name_exits_2_before_any_change(self):
        # Add a TLC skill with the exact same name as an own skill (`doctor`)
        self._add_tlc_skill(self.tlc_clone, "(dev)", "doctor", "doctor", "Clashing skill.")
        self.tlc_list.write_text("the-fool\ndoctor\n", encoding="utf-8")
        self.clear_log()
        res = self.run_sp("use", "both")
        self.assertEqual(res.returncode, 2)
        self.assertIn("name collision", res.stderr)
        self.assertIn("doctor", res.stderr)
        self.assertFalse(self.state_file().exists())
        self.assertFalse((self.plugins_dir / "tlc-agy-pack").exists())
        self.assertEqual(self.log_lines(), [])

    def test_collision_frontmatter_name_exits_2_before_any_change(self):
        # Own plugin has a skill whose name matches TLC's frontmatter name `technical-design-doc-creator`
        sdir = self.plugins_dir / "smart-agy-suite" / "skills" / "technical-design-doc-creator"
        sdir.mkdir(parents=True)
        (sdir / "SKILL.md").write_text(
            "---\nname: technical-design-doc-creator\ndescription: Own TDD.\n---\n",
            encoding="utf-8",
        )
        self.clear_log()
        res = self.run_sp("use", "both")
        self.assertEqual(res.returncode, 2)
        self.assertIn("technical-design-doc-creator", res.stderr)
        self.assertEqual(self.log_lines(), [])

    def test_collision_with_skillpack_in_tlc_mode_exits_2(self):
        self._add_tlc_skill(self.tlc_clone, "(dev)", "skillpack", "skillpack", "Clashes switcher.")
        self.tlc_list.write_text("the-fool\nskillpack\n", encoding="utf-8")
        res = self.run_sp("use", "tlc")
        self.assertEqual(res.returncode, 2)
        self.assertIn("skillpack", res.stderr)

    def test_list_packs_and_wildcard(self):
        r = self.run_sp("list", "tlc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("tlc   the-fool", r.stdout)
        self.assertIn("tlc   skillpack", r.stdout)
        self.assertNotIn("unlisted-skill", r.stdout)

        self.tlc_list.write_text("*\n", encoding="utf-8")
        r_all = self.run_sp("list", "tlc")
        self.assertEqual(r_all.returncode, 0, r_all.stderr)
        self.assertIn("unlisted-skill", r_all.stdout)

    def test_partial_failure_does_not_save_state(self):
        res = self.run_sp("use", "tlc", extra_env={"FAKE_AGY_FAIL_ON": "plugin disable smart-agy-suite"})
        self.assertEqual(res.returncode, 1)
        self.assertIn("partial switch", res.stderr)
        self.assertFalse(self.state_file().exists())

    def test_update_tlc_refuses_dirty_clone(self):
        (self.tlc_clone / "DIRTY.txt").write_text("local edit\n", encoding="utf-8")
        res = self.run_sp("update", "tlc")
        self.assertEqual(res.returncode, 1)
        self.assertIn("local changes", res.stderr)

    def test_update_tlc_preview_and_apply_preserves_enabled_and_disabled(self):
        # Start in mine mode with tlc-agy-pack installed & disabled
        self.assertEqual(self.run_sp("use", "tlc").returncode, 0)
        self.assertEqual(self.run_sp("use", "mine").returncode, 0)
        self.assertFalse(self.plugin_states()["tlc-agy-pack"])

        # Push an upstream commit changing a listed skill (`the-fool`) and an unlisted skill
        (self.tlc_seed / "packages/skills-catalog/skills/(decision-making)/the-fool/SKILL.md").write_text(
            "---\nname: the-fool\ndescription: Updated description v2.\n---\n# the-fool v2\n",
            encoding="utf-8",
        )
        (self.tlc_seed / "packages/skills-catalog/skills/(other)/unlisted-skill/SKILL.md").write_text(
            "---\nname: unlisted-skill\ndescription: Updated unlisted.\n---\n# unlisted v2\n",
            encoding="utf-8",
        )
        git(self.tlc_seed, "add", ".")
        git(self.tlc_seed, "commit", "-m", "feat: update the-fool and unlisted-skill")
        git(self.tlc_seed, "push", "origin", "main")
        new_sha = git(self.tlc_seed, "rev-parse", "--short", "HEAD")

        # Preview without --apply: lists commit & changed skills, does NOT move clone HEAD
        r_prev = self.run_sp("update", "tlc")
        self.assertEqual(r_prev.returncode, 0, r_prev.stderr)
        self.assertIn("1 new commit(s)", r_prev.stdout)
        self.assertIn("changed skill the-fool (in your list)", r_prev.stdout)
        self.assertIn("changed skill unlisted-skill\n", r_prev.stdout)
        self.assertEqual(git(self.tlc_clone, "rev-parse", "--short", "HEAD"), self.tlc_head)

        # Apply in mine mode: fast-forwards, rebuilds & reinstalls tlc-agy-pack, KEEPS IT DISABLED
        r_apply = self.run_sp("update", "tlc", "--apply")
        self.assertEqual(r_apply.returncode, 0, r_apply.stderr)
        self.assertEqual(git(self.tlc_clone, "rev-parse", "--short", "HEAD"), new_sha)
        self.assertFalse(self.plugin_states()["tlc-agy-pack"])
        self.assertEqual(self.read_state()["tlc_commit"], new_sha)
        self.assertIn("v2", (self.plugins_dir / "tlc-agy-pack/skills/the-fool/SKILL.md").read_text())

        # Now switch to tlc (enabled), push another commit, and verify --apply KEEPS IT ENABLED
        self.assertEqual(self.run_sp("use", "tlc").returncode, 0)
        self.assertTrue(self.plugin_states()["tlc-agy-pack"])
        (self.tlc_seed / "packages/skills-catalog/skills/(development)/tlc-plan/SKILL.md").write_text(
            "---\nname: tlc-plan\ndescription: Updated plan v3.\n---\n# tlc-plan v3\n",
            encoding="utf-8",
        )
        git(self.tlc_seed, "add", ".")
        git(self.tlc_seed, "commit", "-m", "feat: update tlc-plan")
        git(self.tlc_seed, "push", "origin", "main")
        sha3 = git(self.tlc_seed, "rev-parse", "--short", "HEAD")

        r_apply2 = self.run_sp("update", "tlc", "--apply")
        self.assertEqual(r_apply2.returncode, 0, r_apply2.stderr)
        self.assertTrue(self.plugin_states()["tlc-agy-pack"])
        self.assertEqual(self.read_state()["tlc_commit"], sha3)

    def test_update_apply_validates_list_before_merging(self):
        (self.tlc_seed / "README.md").write_text("bump\n", encoding="utf-8")
        git(self.tlc_seed, "add", ".")
        git(self.tlc_seed, "commit", "-m", "bump")
        git(self.tlc_seed, "push", "origin", "main")

        self.tlc_list.write_text("bad skill name!\n", encoding="utf-8")
        res = self.run_sp("update", "tlc", "--apply")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(git(self.tlc_clone, "rev-parse", "--short", "HEAD"), self.tlc_head)


class TestDoctorIntegration(SkillpackTestBase):
    def setUp(self):
        super().setUp()
        # Create a fake vault dir so doctor's vault check doesn't fail on missing vault
        self.vault = self.home / "Knowledge" / "Main_Vault" / "Main Vault"
        self.vault.mkdir(parents=True)
        # Put a minimal vault.py and scan.py under a copy of doctor's plugin root?
        # Even simpler: run doctor.py directly with HOME=self.home, PATH prefixed with fake agy,
        # and OBSIDIAN_VAULT=self.vault.

    def run_doctor(self) -> tuple[int, list[dict]]:
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        agy_link = bin_dir / "agy"
        if not agy_link.exists():
            shutil.copy2(self.fake_agy, agy_link)
            os.chmod(agy_link, 0o755)
        env = {
            **os.environ,
            "HOME": str(self.home),
            "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
            "OBSIDIAN_VAULT": str(self.vault),
            "FAKE_AGY_HOME": str(self.home),
        }
        res = subprocess.run(
            [sys.executable, str(DOCTOR_PY), "--json"],
            capture_output=True, text=True, env=env,
        )
        return res.returncode, json.loads(res.stdout)

    def test_doctor_exits_0_in_every_pack(self):
        for pack in ("tlc", "both", "mine"):
            r = self.run_sp("use", pack)
            self.assertEqual(r.returncode, 0, r.stderr)
            code, items = self.run_doctor()
            errors = [i for i in items if i["status"] == "❌"]
            self.assertEqual(code, 0, f"pack={pack} had errors: {errors}")
            if pack == "tlc":
                info_disabled = [
                    i for i in items
                    if i["area"] == "plugin" and i["status"] == "ℹ️" and "gabriel-agy-suite" in i["msg"]
                ]
                self.assertEqual(len(info_disabled), 1, items)
            if pack == "mine":
                info_tlc = [
                    i for i in items
                    if i["area"] == "plugin" and i["status"] == "ℹ️" and "tlc-agy-pack" in i["msg"]
                ]
                self.assertEqual(len(info_tlc), 1, items)
            commit_ok = [
                i for i in items
                if i["area"] == "skillpack" and i["status"] == "✅" and self.tlc_head in i["msg"]
            ]
            self.assertTrue(commit_ok, items)

    def test_doctor_flags_unexpected_core_disable_in_mine_mode(self):
        self.assertEqual(self.run_sp("use", "mine").returncode, 0)
        subprocess.run(
            [str(self.fake_agy), "plugin", "disable", "gabriel-agy-suite"],
            check=True, env={**os.environ, "FAKE_AGY_HOME": str(self.home)},
        )
        code, items = self.run_doctor()
        self.assertEqual(code, 1)
        core_err = [i for i in items if i["status"] == "❌" and "gabriel-agy-suite" in i["msg"]]
        self.assertTrue(core_err, items)

    def test_doctor_flags_tlc_commit_mismatch_in_tlc_mode(self):
        self.assertEqual(self.run_sp("use", "tlc").returncode, 0)
        st = self.read_state()
        st["tlc_commit"] = "deadbee"
        self.state_file().write_text(json.dumps(st), encoding="utf-8")
        code, items = self.run_doctor()
        self.assertEqual(code, 1)
        mismatch = [i for i in items if i["area"] == "skillpack" and i["status"] == "❌"]
        self.assertTrue(mismatch, items)

    def test_doctor_flags_corrupt_skillpack_state(self):
        self.state_file().write_text("{corrupt", encoding="utf-8")
        code, items = self.run_doctor()
        self.assertEqual(code, 1)
        corrupt = [i for i in items if i["area"] == "skillpack" and i["status"] == "❌"]
        self.assertTrue(corrupt, items)


if __name__ == "__main__":
    unittest.main(verbosity=2)
