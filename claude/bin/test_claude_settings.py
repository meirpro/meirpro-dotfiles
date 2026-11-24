#!/usr/bin/env python3
"""Tests for claude-settings. Run: python3 claude/bin/test_claude_settings.py

Each case runs the real script in a throwaway HOME with its own public and
private sources, so nothing here can touch the live ~/.claude."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "claude-settings"


class Env:
    def __init__(self, public: dict, private: dict | None):
        self.dir = Path(tempfile.mkdtemp())
        self.home = self.dir / "home"
        (self.home / ".claude").mkdir(parents=True)
        self.public = self.dir / "public.json"
        self.private = self.dir / "private.json"
        self.public.write_text(json.dumps(public))
        if private is not None:
            self.private.write_text(json.dumps(private))
        self.live = self.home / ".claude/settings.json"
        self.snap = self.home / ".claude/.settings.built.json"

    def run(self, *args: str) -> subprocess.CompletedProcess:
        env = dict(
            os.environ,
            HOME=str(self.home),
            CLAUDE_SETTINGS_PUBLIC=str(self.public),
            CLAUDE_SETTINGS_PRIVATE=str(self.private),
        )
        return subprocess.run(
            ["python3", str(SCRIPT), *args], env=env, capture_output=True, text=True
        )

    def read(self, path: Path) -> dict:
        return json.loads(path.read_text())


PUB = {"language": "x", "permissions": {"allow": ["Read"]}}
PRIV = {"autoMode": {"soft_deny": ["$defaults"]}}


class Build(unittest.TestCase):
    def test_merges_public_and_private(self):
        e = Env(PUB, PRIV)
        r = e.run("build")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(e.read(e.live), {**PUB, **PRIV})
        self.assertEqual(e.read(e.snap), e.read(e.live))

    def test_refuses_a_key_in_both_sources(self):
        e = Env(PUB, {"language": "y"})
        r = e.run("build")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("language", r.stderr)
        self.assertFalse(e.live.exists())

    def test_refuses_to_discard_an_agent_edit(self):
        e = Env(PUB, PRIV)
        e.run("build")
        live = e.read(e.live)
        live["permissions"]["allow"].append("Bash(ls:*)")
        e.live.write_text(json.dumps(live))
        r = e.run("build")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("absorb", r.stderr)
        self.assertIn("Bash(ls:*)", e.live.read_text())  # untouched

    def test_first_build_over_an_unknown_file_needs_force(self):
        e = Env(PUB, PRIV)
        e.live.write_text(json.dumps({"something": "else"}))
        self.assertNotEqual(e.run("build").returncode, 0)
        self.assertEqual(e.run("build", "--force").returncode, 0)
        self.assertEqual(e.read(e.live), {**PUB, **PRIV})

    def test_never_writes_through_a_symlink(self):
        e = Env(PUB, PRIV)
        e.live.symlink_to(e.public)  # the old setup: live -> public repo
        e.run("build", "--force")
        self.assertFalse(e.live.is_symlink())
        self.assertNotIn("autoMode", e.public.read_text())

    def test_refuses_an_unsafe_public_base(self):
        e = Env({**PUB, "autoMode": {}}, {})
        r = e.run("build")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("private-only", r.stderr)

    def test_warns_when_the_private_overlay_is_missing(self):
        e = Env(PUB, None)
        r = e.run("build")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARNING", r.stderr)
        self.assertEqual(e.read(e.live), PUB)


class Absorb(unittest.TestCase):
    def built(self) -> Env:
        e = Env(PUB, PRIV)
        self.assertEqual(e.run("build").returncode, 0)
        return e

    def edit_live(self, e: Env, fn) -> None:
        live = e.read(e.live)
        fn(live)
        e.live.write_text(json.dumps(live, indent="\t"))  # the formatter's style

    def test_sends_a_public_key_back_to_public(self):
        e = self.built()
        self.edit_live(e, lambda d: d["permissions"]["allow"].append("Bash(ls:*)"))
        r = e.run("absorb")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Bash(ls:*)", e.read(e.public)["permissions"]["allow"])
        self.assertEqual(e.read(e.private), PRIV)
        self.assertEqual(e.run("build").returncode, 0)  # in sync again

    def test_sends_a_private_key_back_to_private(self):
        e = self.built()
        self.edit_live(e, lambda d: d["autoMode"]["soft_deny"].append("Bash(rm:*)"))
        e.run("absorb")
        self.assertIn("Bash(rm:*)", e.read(e.private)["autoMode"]["soft_deny"])
        self.assertEqual(e.read(e.public), PUB)

    def test_a_new_key_goes_private(self):
        e = self.built()
        self.edit_live(e, lambda d: d.__setitem__("newThing", True))
        r = e.run("absorb")
        self.assertIn("new key", r.stdout)
        self.assertTrue(e.read(e.private)["newThing"])
        self.assertNotIn("newThing", e.read(e.public))

    def test_a_removed_key_is_removed_from_its_owner(self):
        e = self.built()
        self.edit_live(e, lambda d: d.pop("language"))
        e.run("absorb")
        self.assertNotIn("language", e.read(e.public))

    def test_stops_on_a_conflict(self):
        e = self.built()
        self.edit_live(e, lambda d: d.__setitem__("language", "from-agent"))
        e.public.write_text(json.dumps({**PUB, "language": "from-source"}))
        r = e.run("absorb")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("language", r.stderr)
        self.assertEqual(e.read(e.public)["language"], "from-source")

    def test_will_not_publish_a_home_path(self):
        e = self.built()
        self.edit_live(
            e, lambda d: d["permissions"]["allow"].append("Read(/Users/someone/x)")
        )
        r = e.run("absorb")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("/Users/", e.public.read_text())

    def test_reindenting_alone_is_not_an_edit(self):
        e = self.built()
        self.edit_live(e, lambda d: None)
        r = e.run("absorb")
        self.assertIn("nothing to absorb", r.stdout)


class Check(unittest.TestCase):
    def test_in_sync_after_build(self):
        e = Env(PUB, PRIV)
        e.run("build")
        self.assertEqual(e.run("check").returncode, 0)

    def test_reports_an_agent_edit(self):
        e = Env(PUB, PRIV)
        e.run("build")
        e.live.write_text(json.dumps({**PUB, **PRIV, "language": "z"}))
        r = e.run("check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("language", r.stdout)


class Lint(unittest.TestCase):
    def test_flags_tokens_and_private_keys(self):
        for bad in (
            {"remote": {"defaultEnvironmentId": "env_1"}},
            {"env": {"X": "ghp_" + "a" * 36}},
            {"hooks": {"Stop": [{"hooks": [{"command": "/Users/me/x"}]}]}},
        ):
            e = Env(bad, {})
            self.assertNotEqual(e.run("lint").returncode, 0, bad)

    def test_passes_a_clean_base(self):
        self.assertEqual(Env(PUB, {}).run("lint").returncode, 0)


G_PUB = {"hooks": [{"type": "command", "command": "bash ~/.claude/hooks/ts_check.sh"}]}
G_PRIV = {"hooks": [{"type": "command", "command": "bash ~/.claude/hooks.private/tracker.sh"}]}
G_NEW = {"hooks": [{"type": "command", "command": "~/.vibe-island/bin/bridge"}]}
MPUB = {**PUB, "hooks": {"Stop": [G_PUB]}, "enabledPlugins": {"a@m": True}}
MPRIV = {**PRIV, "hooks": {"Stop": [G_PRIV], "SessionEnd": [G_PRIV]}, "enabledPlugins": {"mine@private": False}}


class MergedKeys(unittest.TestCase):
    """`hooks`, `enabledPlugins`, `extraKnownMarketplaces` may be in both sources;
    they merge entry by entry and absorb entry by entry."""

    def built(self) -> Env:
        e = Env(MPUB, MPRIV)
        self.assertEqual(e.run("build").returncode, 0)
        return e

    def edit_live(self, e: Env, fn) -> None:
        live = e.read(e.live)
        fn(live)
        e.live.write_text(json.dumps(live, indent="\t"))

    def test_hooks_merge_per_event_public_first(self):
        e = self.built()
        live = e.read(e.live)
        self.assertEqual(live["hooks"]["Stop"], [G_PUB, G_PRIV])
        self.assertEqual(live["hooks"]["SessionEnd"], [G_PRIV])
        self.assertEqual(live["enabledPlugins"], {"a@m": True, "mine@private": False})

    def test_refuses_the_same_hook_group_in_both(self):
        e = Env(MPUB, {**MPRIV, "hooks": {"Stop": [G_PUB]}})
        r = e.run("build")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("hooks.Stop", r.stderr)

    def test_refuses_the_same_plugin_in_both(self):
        e = Env(MPUB, {**MPRIV, "enabledPlugins": {"a@m": False}})
        r = e.run("build")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("a@m", r.stderr)

    def test_a_hook_an_installer_added_goes_private(self):
        e = self.built()
        self.edit_live(e, lambda d: d["hooks"].__setitem__("Notification", [G_NEW]))
        r = e.run("absorb")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("new entry", r.stdout)
        self.assertEqual(e.read(e.private)["hooks"]["Notification"], [G_NEW])
        self.assertEqual(e.read(e.public)["hooks"], MPUB["hooks"])
        self.assertEqual(e.run("build").returncode, 0)

    def test_a_removed_hook_leaves_its_owner_only(self):
        e = self.built()
        self.edit_live(e, lambda d: d["hooks"].__setitem__("Stop", [G_PRIV]))  # public group gone
        r = e.run("absorb")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Stop", e.read(e.public).get("hooks", {}))
        self.assertEqual(e.read(e.private)["hooks"], MPRIV["hooks"])

    def test_a_public_plugin_toggle_goes_public_a_new_plugin_goes_private(self):
        e = self.built()
        self.edit_live(e, lambda d: d["enabledPlugins"].update({"a@m": False, "fresh@m": True}))
        r = e.run("absorb")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(e.read(e.public)["enabledPlugins"], {"a@m": False})
        self.assertEqual(e.read(e.private)["enabledPlugins"], {"mine@private": False, "fresh@m": True})

    def test_a_new_hook_goes_private_even_when_private_had_none(self):
        e = Env({**PUB, "hooks": {"Stop": [G_PUB]}}, PRIV)
        self.assertEqual(e.run("build").returncode, 0)
        self.edit_live(e, lambda d: d["hooks"]["Stop"].append(G_NEW))
        r = e.run("absorb")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(e.read(e.private)["hooks"], {"Stop": [G_NEW]})
        self.assertEqual(e.read(e.public)["hooks"], {"Stop": [G_PUB]})


# What Vibe Island's own entries look like: the gated one we build, and the
# ungated one the app writes (its "Repair hooks" button, a reinstall); that
# command is copied from the pre-gate settings backup of 2026-09-29.
# The pattern is written `[-]` so it cannot match the guard's own command
# line, which carries the pattern as an argument.
VI = "vibe-island[-]bridge"
GATED = {
    "hooks": [
        {
            "type": "command",
            "command": "/bin/sh -c '[ -S \"$HOME/.vibe-island/run/vibe-island.sock\" ] || exit 0; "
            "\"$HOME/.vibe-island/bin/vibe-island-bridge\" --source claude'",
        }
    ]
}
UNGATED = {
    "hooks": [
        {
            "type": "command",
            "command": "/bin/sh -c '[ -x \"$HOME/.vibe-island/bin/vibe-island-bridge\" ] && "
            "\"$HOME/.vibe-island/bin/vibe-island-bridge\" --source claude; exit 0'",
        }
    ]
}
G_OTHER = {"hooks": [{"type": "command", "command": "bash ~/.claude/hooks/other.sh"}]}
G_GUARD = {
    "hooks": [
        {
            "type": "command",
            "command": f"~/.claude/hooks/deferred-check settings-guard -- claude-settings revert-hooks '{VI}'",
        }
    ]
}


class RevertHooks(unittest.TestCase):
    def built(self) -> Env:
        e = Env({**PUB, "hooks": {"Stop": [G_PUB]}}, {**PRIV, "hooks": {"Stop": [GATED]}})
        self.assertEqual(e.run("build").returncode, 0)
        return e

    def edit_live(self, e: Env, change) -> None:
        live = e.read(e.live)
        change(live)
        e.live.write_text(json.dumps(live))

    def test_in_sync_says_nothing(self):
        e = self.built()
        r = e.run("revert-hooks", VI)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_an_added_ungated_entry_is_reverted(self):
        e = self.built()
        self.edit_live(e, lambda d: d["hooks"].setdefault("UserPromptSubmit", []).append(UNGATED))
        r = e.run("revert-hooks", VI)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("1 added", r.stdout)
        self.assertEqual(e.read(e.live), e.read(e.snap))

    def test_gated_replaced_by_ungated_is_reverted(self):
        e = self.built()
        self.edit_live(e, lambda d: d["hooks"].update({"Stop": [G_PUB, UNGATED]}))
        r = e.run("revert-hooks", VI)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("1 added, 1 removed", r.stdout)
        self.assertEqual(e.read(e.live), e.read(e.snap))

    def test_any_other_edit_leaves_the_file_alone(self):
        e = self.built()

        def both(d):
            d["hooks"]["Stop"].append(UNGATED)
            d["permissions"]["allow"].append("Bash(ls)")

        self.edit_live(e, both)
        edited = e.read(e.live)
        r = e.run("revert-hooks", VI)
        self.assertEqual(r.returncode, 1)
        self.assertIn("permissions", r.stdout)
        self.assertIn("changed too", r.stdout)
        self.assertEqual(e.read(e.live), edited)

    def test_an_edit_to_another_hook_is_not_reverted(self):
        e = self.built()
        self.edit_live(e, lambda d: d["hooks"]["Stop"].append(G_OTHER))
        edited = e.read(e.live)
        r = e.run("revert-hooks", VI)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("changed too", r.stdout)
        self.assertEqual(e.read(e.live), edited)

    def test_the_guards_own_entry_does_not_match_its_pattern(self):
        e = self.built()
        self.edit_live(e, lambda d: d["hooks"]["Stop"].append(G_GUARD))
        r = e.run("revert-hooks", VI)
        self.assertEqual(r.returncode, 1, "an edit to the guard's own entry must not be reverted as Vibe Island's")

    def test_a_model_switch_alone_is_nothing_to_do(self):
        e = self.built()
        self.edit_live(e, lambda d: d.__setitem__("modelSettings", {"m": {"effortLevel": "low"}}))
        r = e.run("revert-hooks", VI)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_reverting_hooks_keeps_the_live_model(self):
        e = self.built()

        def both(d):
            d["hooks"].setdefault("UserPromptSubmit", []).append(UNGATED)
            d["effortLevel"] = "low"

        self.edit_live(e, both)
        r = e.run("revert-hooks", VI)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertEqual(e.read(e.live)["effortLevel"], "low")
        self.assertNotIn("UserPromptSubmit", e.read(e.live)["hooks"])


SEED_PUB = {**PUB, "effortLevel": "medium"}
SEED_PRIV = {**PRIV, "model": "opus", "modelSettings": {"m": {"effortLevel": "xhigh"}}}


class SeedOnlyKeys(unittest.TestCase):
    """model / modelSettings / effortLevel: Claude Code rewrites them on every
    /model or /effort switch. A source value seeds a live file that has none;
    after that the live value wins and no command counts it as an edit."""

    def built(self) -> Env:
        e = Env(SEED_PUB, SEED_PRIV)
        self.assertEqual(e.run("build").returncode, 0)
        return e

    def switch_effort(self, e: Env) -> None:
        live = e.read(e.live)
        live["modelSettings"] = {"m": {"effortLevel": "medium"}}
        live["effortLevel"] = "high"
        live["model"] = "sonnet"
        e.live.write_text(json.dumps(live))

    def test_first_build_seeds_them_from_the_sources(self):
        e = self.built()
        live = e.read(e.live)
        self.assertEqual(live["effortLevel"], "medium")
        self.assertEqual(live["modelSettings"], {"m": {"effortLevel": "xhigh"}})
        self.assertEqual(live["model"], "opus")

    def test_check_ignores_a_switch(self):
        e = self.built()
        self.switch_effort(e)
        r = e.run("check")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("in sync", r.stdout)

    def test_check_still_reports_a_real_edit_beside_a_switch(self):
        e = self.built()
        self.switch_effort(e)
        live = e.read(e.live)
        live["permissions"]["allow"].append("Bash(ls)")
        e.live.write_text(json.dumps(live))
        r = e.run("check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("permissions", r.stdout)
        self.assertNotIn("model", r.stdout)

    def test_build_keeps_the_live_values(self):
        e = self.built()
        self.switch_effort(e)
        r = e.run("build")
        self.assertEqual(r.returncode, 0, r.stderr)
        live = e.read(e.live)
        self.assertEqual(live["modelSettings"], {"m": {"effortLevel": "medium"}})
        self.assertEqual((live["effortLevel"], live["model"]), ("high", "sonnet"))

    def test_force_build_keeps_the_live_values_too(self):
        e = self.built()
        self.switch_effort(e)
        self.assertEqual(e.run("build", "--force").returncode, 0)
        self.assertEqual(e.read(e.live)["model"], "sonnet")

    def test_absorb_moves_nothing(self):
        e = self.built()
        self.switch_effort(e)
        r = e.run("absorb")
        self.assertIn("nothing to absorb", r.stdout)
        self.assertEqual(e.read(e.public), SEED_PUB)
        self.assertEqual(e.read(e.private), SEED_PRIV)


if __name__ == "__main__":
    unittest.main()
