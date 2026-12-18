"""The pre-commit sweep for addresses, hostnames and tokens (success criterion 8)."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "sweep.py"


def load_sweep() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sweep", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sweep = load_sweep()


@pytest.mark.parametrize(
    "octets",
    [(10, 0, 0, 1), (192, 168, 0, 1), (172, 16, 0, 1), (100, 64, 0, 1)],
)
def test_private_addresses_are_found(octets: tuple[int, ...]) -> None:
    line = "host at " + ".".join(map(str, octets))
    assert sweep.findings(line, None, [])


@pytest.mark.parametrize("line", ["v1.0.0", "8.8.8.8", "100.200.1.1", "version 10.1"])
def test_public_or_short_numbers_pass(line: str) -> None:
    assert sweep.findings(line, None, []) == []


def test_token_shaped_string_is_found() -> None:
    assert sweep.findings("key: " + "a1B2" * 10, None, [])


def test_long_identifiers_are_not_tokens() -> None:
    assert sweep.findings("def test_listed_names_match_whole_words_any_case", None, []) == []


@pytest.mark.parametrize(
    "line",
    [
        ".mdi-numeric-9-plus-box-multiple-outline::before",
        "mdi-battery-charging-wireless-10",
        "mdi-printer-3d-nozzle-alert-outline",
    ],
)
def test_words_and_numbers_joined_are_not_tokens(line: str) -> None:
    assert sweep.findings(line, None, []) == []


@pytest.mark.parametrize(
    "line",
    [
        "id: " + "-".join(["3f2a9c1e", "7b4d", "4e8a", "9c2f", "1a2b3c4d5e6f"]),
        "token: ghp-" + "x9Kq2" * 7,
        "sha: " + "9fceb02d" * 5,
        "key_" + "a1b2c3" * 6,
    ],
)
def test_keys_hashes_and_uuids_are_still_tokens(line: str) -> None:
    assert sweep.findings(line, None, [])


def test_listed_names_match_whole_words_any_case() -> None:
    names = sweep.name_pattern(["examplehost", "example.net"])
    assert sweep.findings("runs on ExampleHost", names, [])
    assert sweep.findings("see jikido.example.net", names, [])
    assert sweep.findings("examplehostish", names, []) == []
    assert sweep.findings("examplehost-mail", names, [])
    assert sweep.findings("mail.examplehost", names, [])


def test_allowed_phrase_is_removed_before_matching() -> None:
    names = sweep.name_pattern(["examplehost"])
    assert sweep.findings("the Examplehost Sutra", names, ["Examplehost Sutra"]) == []


def test_no_names_gives_no_pattern() -> None:
    assert sweep.name_pattern([]) is None


def test_read_lines_skips_comments_and_missing(tmp_path: Path) -> None:
    listed = tmp_path / "names"
    listed.write_text("# comment\n\nexamplehost\n", encoding="utf-8")
    assert sweep.read_lines(listed) == ["examplehost"]
    assert sweep.read_lines(tmp_path / "absent") == []


def test_main_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    clean = tmp_path / "clean.md"
    clean.write_text("nothing here\n", encoding="utf-8")
    dirty = tmp_path / "dirty.md"
    dirty.write_text("ip " + ".".join(map(str, (192, 168, 0, 5))) + "\n", encoding="utf-8")
    binary = tmp_path / "icon.png"
    binary.write_bytes(b"\xff\xfe\x00")
    assert sweep.main([str(clean), str(binary), str(tmp_path / "gone.md")]) == 0
    assert sweep.main([str(dirty)]) == 1
    assert "dirty.md:1: private address" in capsys.readouterr().out
