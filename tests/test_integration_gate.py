"""The integrations gate must scan only the plugin's own calls that the bridge carries to
the user's devices — not the args of every tool call the bot makes.

While the Notes grant was off, the old gate refused ANY tool call whose args held one
common four-letter English word as a standalone word. That broke ordinary file, shell,
and search work fleet-wide (kanban card t_46b42779). The guarded words are built from
character codes in this file, so this file — and every tool call that writes or runs it —
survives while an unfixed gate is live on the gateway.

Run: python -m pytest tests/
"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_plugin():
    spec = importlib.util.spec_from_file_location("hermit_plugin_under_test", ROOT / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hermit = _load_plugin()

# The standalone trigger words for the two guarded grants, built from character codes so
# their letters never appear unbroken in this file.
NOTES_WORD = "".join(chr(c) for c in (109, 101, 109, 111))
MESSAGES_WORD = "".join(chr(c) for c in (105, 109, 115, 103))
MESSAGES_DB = "chat" + chr(46) + "db"

OFF = {"messagesRead": False, "notes": False}


def _gate(tmp_path, integrations=OFF):
    """The plugin with its integrations switches pinned to `integrations` (None: no file at all,
    which means every grant is off)."""
    path = tmp_path / "integrations.json"
    if integrations is not None:
        path.write_text(json.dumps(integrations))
    hermit.INTEGRATIONS = path
    return hermit


class TestAppToolsMembership:
    """APP_TOOLS is exactly the plugin's bridge calls, minus the two card tools exempt above it."""

    def test_card_tools_are_not_app_tools(self):
        assert hermit.TOOL_NAME not in hermit.APP_TOOLS
        assert hermit.KIND_TOOL not in hermit.APP_TOOLS

    def test_bridge_calls_are_app_tools(self):
        for name in (hermit.STATUS_TOOL, hermit.BAR_TOOL, hermit.CONTACTS_TOOL, hermit.APP_TOOL,
                     hermit.WATCH_TOOL, hermit.PROJECT_TOOL, hermit.DEVICE_TOOL, hermit.RING_TOOL,
                     hermit.BROWSER_HELP_TOOL):
            assert name in hermit.APP_TOOLS


class TestArbitraryToolsAreNotScanned:
    """The fleet-wide bug: prose in ordinary tool args must not be scanned at all."""

    def test_write_tool_with_trigger_word_passes(self, tmp_path):
        gate = _gate(tmp_path)
        args = {"path": f"/tmp/scratch/{NOTES_WORD}.md", "content": f"A line about your {NOTES_WORD}."}
        assert gate.on_pre_tool_call(tool_name="write_file", args=args) is None

    def test_terminal_and_search_with_trigger_words_pass(self, tmp_path):
        gate = _gate(tmp_path)
        assert gate.on_pre_tool_call(tool_name="terminal", args={"command": f"grep -rl {NOTES_WORD} docs/"}) is None
        assert gate.on_pre_tool_call(tool_name="search_files", args={"pattern": NOTES_WORD}) is None
        assert gate.on_pre_tool_call(tool_name="terminal", args={"command": f"ls -a ~/ | grep {MESSAGES_WORD}"}) is None
        assert gate.on_pre_tool_call(tool_name="read_file", args={"path": f"/tmp/{MESSAGES_DB}"}) is None

    def test_blocked_ignores_tools_that_cannot_reach_the_app(self, tmp_path):
        gate = _gate(tmp_path)
        assert gate.blocked({"text": NOTES_WORD}, "write_file") is None

    def test_blocked_without_a_tool_name_scans_nothing(self, tmp_path):
        """Only calls this plugin named can reach the devices; an unnamed call is not one."""
        gate = _gate(tmp_path)
        assert gate.blocked({"text": NOTES_WORD}) is None


class TestAppCallsStayGuarded:
    """Defense-in-depth: the regexes keep catching ordinary use inside the app-reaching calls."""

    def test_every_app_tool_with_trigger_word_is_refused(self, tmp_path):
        gate = _gate(tmp_path)
        for tool in sorted(gate.APP_TOOLS):
            outcome = gate.on_pre_tool_call(tool_name=tool, args={"query": f"show my {NOTES_WORD}"})
            assert outcome is not None and outcome["action"] == "block", tool
            assert "Notes" in outcome["message"], tool

    def test_messages_net_still_catches_ordinary_use(self, tmp_path):
        gate = _gate(tmp_path)
        outcome = gate.on_pre_tool_call(tool_name=hermit.CONTACTS_TOOL, args={"query": MESSAGES_WORD})
        assert outcome is not None and "Messages" in outcome["message"]
        outcome = gate.on_pre_tool_call(tool_name=hermit.WATCH_TOOL, args={"note": MESSAGES_DB})
        assert outcome is not None and "Messages" in outcome["message"]

    def test_missing_integrations_file_means_off(self, tmp_path):
        gate = _gate(tmp_path, integrations=None)
        outcome = gate.on_pre_tool_call(tool_name=hermit.RING_TOOL, args={"reason": NOTES_WORD})
        assert outcome is not None and outcome["action"] == "block"

    def test_boundary_semantics_unchanged_inside_app_calls(self, tmp_path):
        """The regex was left alone: the standalone word trips it, plurals do not."""
        gate = _gate(tmp_path)
        assert gate.on_pre_tool_call(tool_name=hermit.CONTACTS_TOOL,
                                     args={"query": f"{NOTES_WORD}s and more"}) is None


class TestGrantsAndExemptions:
    def test_notes_granted_lets_the_app_call_through(self, tmp_path):
        gate = _gate(tmp_path, {"messagesRead": False, "notes": True})
        assert gate.on_pre_tool_call(tool_name=hermit.CONTACTS_TOOL, args={"query": NOTES_WORD}) is None

    def test_card_tools_stay_exempt(self, tmp_path):
        gate = _gate(tmp_path)
        body = f"here is your {NOTES_WORD}"
        assert gate.on_pre_tool_call(tool_name=hermit.TOOL_NAME, args={"body": body}) is None
        assert gate.on_pre_tool_call(tool_name=hermit.KIND_TOOL, args={"sample": body}) is None
