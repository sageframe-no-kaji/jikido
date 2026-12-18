"""Pushed panels (ho-10.1): a plugin pushes a title and lines; the page places the panel as a
widget, clamps long lines, and keeps its own list of hidden lines, set from edit mode."""

import importlib.util
import json
import re
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from fastapi.testclient import TestClient

from jikido import panels
from jikido.app import create_app
from jikido.config import Settings
from jikido.page import Widgets, parse
from jikido.panels import Panel, PanelStore, Saved

from .conftest import AUTH

PASSWORD = "panel-password"
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
NOW = datetime(2026, 11, 8, 12, tzinfo=UTC)

TASKS = """\
## Today
- [ ] stretch #daily
"""


def line(key: str, text: str = "", **more: str) -> dict[str, str]:
    return {"key": key, "text": text or f"{key} next", **more}


def document(*lines: dict[str, str], name: str = "projects", **more: Any) -> dict[str, Any]:
    return {"panel": name, "title": "Projects", "lines": list(lines), **more}


def make_client(settings: Settings, signed_in: bool = False) -> TestClient:
    editable = Settings(settings.data_dir, settings.push_token, edit_password=PASSWORD)
    client = TestClient(create_app(editable), base_url="https://testserver")
    if signed_in:
        assert client.post("/session", json={"password": PASSWORD}).status_code == 204
    return client


def push(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"/push/panel/{body['panel']}", json=body, headers=AUTH)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def panel_html(html: str, title: str = "Projects") -> str:
    """One panel widget's markup, or empty when it is absent."""
    marker = f'aria-label="Panel: {title}"'
    if marker not in html:
        return ""
    return html.split(marker, 1)[1].split("</section>")[0]


def shown_keys(html: str) -> list[str]:
    """The keys of the lines a panel shows, in order (not its hidden row)."""
    block = html.split('<ul class="lines">', 1)[1].split("</ul>")[0] if "lines" in html else ""
    return re.findall(r'<li class="tone-\w+" data-key="([^"]+)"', block)


def hidden_texts(html: str) -> list[str]:
    if '<details class="panel-hidden">' not in html:
        return []
    block = html.split('<details class="panel-hidden">', 1)[1].split("</details>")[0]
    return re.findall(r'<span class="text">(.*?)</span>', block)


def hide_url(html: str, key: str) -> str:
    found = re.search(rf'hx-post="(/panel/[^"]*hide\?key={re.escape(key)}&amp;line=\w+)"', html)
    assert found, f"no hide button for {key}"
    return found.group(1).replace("&amp;", "&")


@pytest.fixture
def data(settings: Settings) -> Path:
    settings.data_dir.mkdir(parents=True)
    (settings.data_dir / "tasks.md").write_text(TASKS)
    return settings.data_dir


# The push document


def test_a_panel_validates_and_flattens_whitespace() -> None:
    panel = Panel.model_validate(
        document(
            line("garden", "Plan\n\n  the   beds", label=" Garden\n", note="dev", tone="quiet"),
            title="  Pro\njects ",
            link="https://projects.example.com/",
        )
    )
    assert panel.title == "Pro jects"
    assert panel.lines[0].text == "Plan the beds"
    assert panel.lines[0].label == "Garden"
    assert panel.lines[0].tone == "quiet"
    assert Panel.model_validate(document(line("a"))).lines[0].tone == "plain"
    assert panel.expected_every is None


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        (document(line("a"), line("a")), "only once"),
        (document(line("a"), unknown=1), "Extra inputs"),
        (document({"key": "a", "text": "x", "colour": "red"}), "Extra inputs"),
        (document(line("a", " \n ")), "at least 1 character"),
        (document(line("a", "x" * 2001)), "at most 2000"),
        (document(line("a", label="x" * 201)), "at most 200"),
        (document(line("a", note="")), "at least 1 character"),
        (document(line("-bad")), "should match pattern"),
        (document(line("a", tone="warn")), "plain"),
        (document(line("a", link="javascript:alert(1)")), "absolute http"),
        (document(line("a"), link="ftp://example.com/"), "absolute http"),
        (document(line("a"), expected_every="60"), "valid integer"),
        (document(line("a"), expected_every=0), "greater than or equal"),
        ({"panel": "p", "lines": []}, "title"),
        (document(*[line(f"k{i}") for i in range(501)]), "at most 500"),
        (document(line("a"), name="Bad Name"), "should match pattern"),
    ],
)
def test_a_bad_panel_is_refused(body: dict[str, Any], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        Panel.model_validate(body)


def test_the_fingerprint_follows_every_field() -> None:
    base = Panel.model_validate(document(line("a", "x"))).lines[0].fingerprint
    assert Panel.model_validate(document(line("a", "x"))).lines[0].fingerprint == base
    for change in ({"text": "y"}, {"note": "n"}, {"label": "L"}, {"tone": "quiet"}):
        changed = Panel.model_validate(document(line("a", "x") | change)).lines[0]
        assert changed.fingerprint != base


# The push API


def test_a_push_is_stored_and_answered(client: TestClient, settings: Settings) -> None:
    result = push(client, document(line("garden"), line("shed")))
    assert result["stored"] == "projects.json" and result["lines"] == 2
    saved = PanelStore(settings.data_dir).read("projects")
    assert [found.key for found in saved.panel.lines] == ["garden", "shed"]
    assert saved.received.isoformat() == result["received"]


def test_a_refused_push_keeps_the_last_good_panel(client: TestClient, settings: Settings) -> None:
    push(client, document(line("garden")))
    bad = client.post("/push/panel/projects", json=document(line("a"), line("a")), headers=AUTH)
    assert bad.status_code == 422 and "only once" in bad.text
    other = client.post("/push/panel/other", json=document(line("a")), headers=AUTH)
    assert other.status_code == 422 and "match the name" in other.text
    assert client.post("/push/panel/projects", json=document()).status_code == 401
    big = client.post("/push/panel/projects", content=b"x" * (1024 * 1024 + 1), headers=AUTH)
    assert big.status_code == 413
    lines = PanelStore(settings.data_dir).read("projects").panel.lines
    assert [found.key for found in lines] == ["garden"]


def test_the_store_skips_a_bad_file(settings: Settings) -> None:
    store = PanelStore(settings.data_dir)
    store.save(Panel.model_validate(document(line("a"))), NOW)
    (store.directory / "broken.json").write_text("{")
    (store.directory / "moved.json").write_bytes((store.directory / "projects.json").read_bytes())
    found, notices = store.load()
    assert [saved.panel.panel for saved in found] == ["projects"]
    assert notices == [
        "panels/broken.json: cannot read a valid panel; push it again",
        "panels/moved.json: cannot read a valid panel; push it again",
    ]
    with pytest.raises(ValueError, match="invalid panel name"):
        store.read("../x")


def test_a_reporter_cannot_use_the_panel_namespace(client: TestClient) -> None:
    body = {
        "reporter": "r",
        "expected_every": 60,
        "entries": [{"subject": "panel:projects", "state": "ok"}],
    }
    response = client.post("/push/report/r", json=body, headers=AUTH)
    assert response.status_code == 422 and "panel subjects are reserved" in response.text


# On the page


def test_a_panel_shows_its_lines_signed_out(settings: Settings, data: Path) -> None:
    client = make_client(settings)
    push(
        client,
        document(
            line(
                "garden",
                "Plan <b>the beds</b>",
                label="Garden",
                note="dev",
                link="https://g.example.com/",
            ),
            line("shed", "no next step set", tone="quiet"),
            line("pond", "Fit the pump", tone="strong", link="https://p.example.com/"),
            link="https://projects.example.com/",
        ),
    )
    html = panel_html(client.get("/").text)
    assert shown_keys(html) == ["garden", "shed", "pond"]
    assert '<h2><a href="https://projects.example.com/">Projects</a></h2>' in html
    assert 'data-widget="panel:projects"' in html
    assert '<a href="https://g.example.com/">Garden</a>' in html
    assert "Plan &lt;b&gt;the beds&lt;/b&gt;" in html
    assert '<span class="note">dev</span>' in html
    assert 'class="tone-quiet" data-key="shed"' in html
    assert 'class="tone-strong" data-key="pond"' in html
    assert '<a class="go" href="https://p.example.com/"' in html
    assert "panel-hide" not in html and "panel-hidden" not in html


def test_an_unplaced_panel_follows_the_lists_on_the_right(settings: Settings, data: Path) -> None:
    client = make_client(settings)
    push(client, document(line("a"), name="zebra"))
    push(client, document(line("a"), name="apple"))
    right = client.get("/partials/side/right").text
    assert right.index("List: Today") < right.index('data-panel="apple"')
    assert right.index('data-panel="apple"') < right.index('data-panel="zebra"')
    assert 'data-panel="apple"' not in client.get("/partials/side/left").text


def test_widgets_place_a_panel() -> None:
    assert parse("widgets: {left: ['panel:projects']}").widgets.left == ["panel:projects"]
    with pytest.raises(ValueError, match="panel:<panel>"):
        parse("widgets: {left: ['panel:Bad']}")
    sides = Widgets(left=["panel:b"]).sides(["today"], ["a", "b"])
    assert sides["left"] == ["act-now", "panel:b", "maintenance", "reports"]
    assert sides["right"] == ["list:today", "panel:a"]


def test_a_placed_panel_never_pushed_shows_nothing(settings: Settings, data: Path) -> None:
    (data / "page.yaml").write_text("widgets: {left: ['panel:projects']}\n")
    client = make_client(settings)
    html = client.get("/").text
    assert "Panel:" not in html and '<p class="notice">' not in html
    push(client, document(line("garden")))
    assert shown_keys(panel_html(client.get("/partials/side/left").text)) == ["garden"]


def test_an_empty_panel_is_absent(settings: Settings, data: Path) -> None:
    client = make_client(settings, signed_in=True)
    push(client, document())
    assert panel_html(client.get("/").text) == ""


def test_the_page_loads_the_panel_script(settings: Settings, data: Path) -> None:
    client = make_client(settings)
    html = client.get("/").text
    assert re.search(r'<script src="/static/panels\.js[^"]*"></script>', html)
    script = client.get("/static/panels.js").text
    assert "htmx.onLoad(bindPanels)" in script


# Silence


def test_a_panel_that_declares_its_interval_goes_silent(settings: Settings, data: Path) -> None:
    store = PanelStore(settings.data_dir)
    quiet = store.save(Panel.model_validate(document(line("a"), expected_every=60)), NOW)
    assert quiet.findings(NOW + timedelta(seconds=120)) == {}
    found = quiet.findings(NOW + timedelta(seconds=121))["panel:projects"]
    assert (found.state, found.problem, found.since) == ("warn", "no push received", NOW)
    never = Saved(panel=Panel.model_validate(document(line("a"))), received=NOW)
    assert never.findings(NOW + timedelta(days=400)) == {}

    client = make_client(settings)
    html = client.get("/").text
    assert 'aria-label="Maintenance"' in html and "no push received" in html
    assert shown_keys(panel_html(html)) == ["a"]
    push(client, document(line("a"), expected_every=60))
    assert "no push received" not in client.get("/").text


# Hiding


def test_hiding_needs_the_session(settings: Settings, data: Path) -> None:
    client = make_client(settings)
    push(client, document(line("garden")))
    assert client.post("/panel/projects/hide?key=garden&line=x").status_code == 401
    assert client.post("/panel/projects/show?key=garden").status_code == 401


def test_a_line_hides_and_shows_again(settings: Settings, data: Path) -> None:
    client = make_client(settings, signed_in=True)
    push(client, document(line("garden"), line("shed", label="Shed")))
    html = panel_html(client.get("/").text)
    assert 'aria-label="Hide garden next"' in html and 'aria-label="Hide Shed"' in html

    response = client.post(hide_url(html, "shed"))
    assert response.status_code == 204 and response.headers["HX-Trigger"] == "jikido-status"
    html = panel_html(client.get("/").text)
    assert shown_keys(html) == ["garden"]
    assert hidden_texts(html) == ["shed next"] and "hidden (1)" in html

    # Signed out, the hidden line stays hidden and is not listed.
    signed_out = panel_html(make_client(settings).get("/").text)
    assert shown_keys(signed_out) == ["garden"] and hidden_texts(signed_out) == []

    assert client.post("/panel/projects/show?key=shed").status_code == 204
    html = panel_html(client.get("/").text)
    assert shown_keys(html) == ["garden", "shed"] and hidden_texts(html) == []
    assert not (data / panels.HIDDEN_FILE).read_text().count("shed")


def test_hiding_is_idempotent_and_refuses_what_is_not_there(settings: Settings, data: Path) -> None:
    client = make_client(settings, signed_in=True)
    push(client, document(line("garden")))
    url = hide_url(panel_html(client.get("/").text), "garden")
    assert client.post(url).status_code == 204
    assert client.post(url).status_code == 204
    assert json.loads((data / panels.HIDDEN_FILE).read_text())["hidden"]["projects"] == [
        {"key": "garden", "line": url.rsplit("=", 1)[1]}
    ]
    assert client.post("/panel/missing/hide?key=garden&line=x").status_code == 404
    assert client.post("/panel/projects/show?key=never-hidden").status_code == 204
    stale = client.post("/panel/projects/hide?key=garden&line=0000")
    assert stale.status_code == 409 and stale.headers["HX-Trigger"] == "jikido-status"
    assert client.post("/panel/projects/hide?key=absent&line=0000").status_code == 409


def test_a_changed_line_shows_again(settings: Settings, data: Path) -> None:
    client = make_client(settings, signed_in=True)
    push(client, document(line("garden", "Plan the beds")))
    client.post(hide_url(panel_html(client.get("/").text), "garden"))
    assert shown_keys(panel_html(client.get("/").text)) == []
    push(client, document(line("garden", "Order the seed")))
    assert shown_keys(panel_html(client.get("/").text)) == ["garden"]
    # Back to what was hidden: hidden again, since the hide is for that line exactly.
    push(client, document(line("garden", "Plan the beds")))
    assert shown_keys(panel_html(client.get("/").text)) == []


def test_a_hidden_line_that_leaves_and_comes_back_stays_hidden(
    settings: Settings, data: Path
) -> None:
    client = make_client(settings, signed_in=True)
    push(client, document(line("garden"), line("shed")))
    client.post(hide_url(panel_html(client.get("/").text), "garden"))
    push(client, document(line("shed")))
    html = panel_html(client.get("/").text)
    assert shown_keys(html) == ["shed"] and hidden_texts(html) == []
    # Another hide keeps the absent key, and drops one whose line has changed.
    client.post(hide_url(html, "shed"))
    push(client, document(line("garden"), line("shed", "changed")))
    assert shown_keys(panel_html(client.get("/").text)) == ["shed"]
    rows = json.loads((data / panels.HIDDEN_FILE).read_text())["hidden"]["projects"]
    assert [row["key"] for row in rows] == ["garden", "shed"]
    push(client, document(line("garden"), line("shed", "changed"), line("pond")))
    client.post(hide_url(panel_html(client.get("/").text), "pond"))
    rows = json.loads((data / panels.HIDDEN_FILE).read_text())["hidden"]["projects"]
    assert [row["key"] for row in rows] == ["garden", "pond"]


def test_a_panel_with_every_line_hidden_shows_only_in_edit_mode(
    settings: Settings, data: Path
) -> None:
    client = make_client(settings, signed_in=True)
    push(client, document(line("garden")))
    client.post(hide_url(panel_html(client.get("/").text), "garden"))
    html = client.get("/").text
    assert 'class="widget panel only-hidden"' in html and "hidden (1)" in html
    assert panel_html(make_client(settings).get("/").text) == ""


def test_the_hidden_list_is_capped(settings: Settings) -> None:
    saved = Saved(panel=Panel.model_validate(document(line("new"))), received=NOW)
    rows = [{"key": f"k{i}", "line": "f"} for i in range(panels.MAX_HIDDEN)]
    settings.data_dir.mkdir(parents=True)
    (settings.data_dir / panels.HIDDEN_FILE).write_text(json.dumps({"hidden": {"projects": rows}}))
    panels.hide(settings.data_dir, saved, "new", saved.panel.lines[0].fingerprint)
    kept = json.loads((settings.data_dir / panels.HIDDEN_FILE).read_text())["hidden"]["projects"]
    assert len(kept) == panels.MAX_HIDDEN
    assert kept[0]["key"] == "k1" and kept[-1]["key"] == "new"


def test_hides_in_other_panels_are_kept(settings: Settings) -> None:
    one = Saved(panel=Panel.model_validate(document(line("a"))), received=NOW)
    two = Saved(panel=Panel.model_validate(document(line("b"), name="two")), received=NOW)
    panels.hide(settings.data_dir, one, "a", one.panel.lines[0].fingerprint)
    panels.hide(settings.data_dir, two, "b", two.panel.lines[0].fingerprint)
    panels.show(settings.data_dir, "projects", "a")
    found, notices = panels.hidden(settings.data_dir)
    assert found == {"two": {"b": two.panel.lines[0].fingerprint}} and notices == []


@pytest.mark.parametrize(
    "content", ["{", '{"hidden": []}', '{"hidden": {"p": [1]}}', '{"other": {}}', "[]"]
)
def test_an_unreadable_hidden_file_hides_nothing(
    settings: Settings, data: Path, content: str
) -> None:
    client = make_client(settings, signed_in=True)
    push(client, document(line("garden")))
    (data / panels.HIDDEN_FILE).write_text(content)
    html = client.get("/").text
    assert shown_keys(panel_html(html)) == ["garden"]
    assert f"{panels.HIDDEN_FILE}: cannot read it; every panel line shows" in html
    # A hide writes the file anew.
    assert client.post(hide_url(panel_html(html), "garden")).status_code == 204
    assert panels.hidden(data)[1] == []
    assert panels.hidden_rows(data, "projects")[0]["key"] == "garden"


def test_panels_leave_tasks_md_alone(settings: Settings, data: Path) -> None:
    client = make_client(settings, signed_in=True)
    push(client, document(line("garden"), line("shed")))
    client.post(hide_url(panel_html(client.get("/").text), "garden"))
    client.post("/panel/projects/show?key=garden")
    assert (data / "tasks.md").read_text() == TASKS


# The example plugin and dataset


def plugin() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "projects_plugin", EXAMPLES / "plugins" / "projects.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_example_plugin_follows_the_producer_rules() -> None:
    projects = plugin()
    status = json.loads((EXAMPLES / "plugins" / "status.json").read_text())
    made = projects.panel(status)
    assert made == json.loads((EXAMPLES / "panels" / "projects.json").read_text())
    panel = Panel.model_validate(made)
    by_key = {found.key: found for found in panel.lines}
    # The most recently updated first.
    assert [found.key for found in panel.lines] == ["garden", "orchard", "pond", "shed"]
    # What is next, then what happened last, a sentence each; open to-dos stay off the line.
    garden = by_key["garden"]
    assert garden.text == (
        "Next: Plan the spring beds, then order the seed. "
        "Last: Turned the compost and cleared the north bed."
    )
    assert (garden.tone, garden.note) == ("plain", "dev · updated 7 Nov")
    assert (by_key["shed"].text, by_key["shed"].tone) == ("no next step set", "quiet")
    # A hold leads and is strong, even when the line is out of date.
    pond = by_key["pond"]
    assert pond.text == (
        "Blocked: waiting on the pump's delivery. Next: Fit the new pump and test the filter. "
        "Last: Drained the pond and lifted the old pump."
    )
    assert (pond.tone, pond.note) == ("strong", "beta · updated 1 Nov · as of 12 Oct")
    long = by_key["orchard"].text
    assert len(long) <= 2000 and long.endswith("where the…") and "**" not in long
    assert projects.cut("word " * 3, 7) == "word…"
    assert projects.cut("abcdefghij", 5) == "abcd…"
    assert projects.plain("# Head\n- one `two`") == "Head one two"
    assert projects.sentence("Go now. Then rest.") == "Go now."
    assert projects.sentence("Go!") == "Go!" and projects.sentence(None) == ""
    assert projects.sentence("go") == "go."


@pytest.mark.parametrize(
    ("project", "text", "tone"),
    [
        ({"next": "Go!", "holdup": "Open: rain"}, "Next: Go!", None),
        (
            {"next": "Go!", "holdup": "BLOCKED: rain", "blocked": True},
            "Blocked: rain. Next: Go!",
            "strong",
        ),
        (
            {"next": "Go", "holdup": "BLOCKED on rain", "blocked": True},
            "Blocked on rain. Next: Go.",
            "strong",
        ),
        (
            {"next": "Go", "holdup": "the rain", "blocked": True},
            "Blocked: the rain. Next: Go.",
            "strong",
        ),
        (
            {"next": "Go", "holdup": None, "blocked": True},
            "Blocked: no reason given. Next: Go.",
            "strong",
        ),
        ({"next": None, "last": "Dug."}, "no next step set. Last: Dug.", "quiet"),
    ],
)
def test_the_example_plugin_leads_with_a_hold_only(
    project: dict[str, Any], text: str, tone: str | None
) -> None:
    found = plugin().line({"id": "x", **project})
    assert (found["text"], found.get("tone")) == (text, tone)


def test_the_example_plugin_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    projects = plugin()
    status = str(EXAMPLES / "plugins" / "status.json")
    assert projects.main([]) == 2
    assert projects.main([status, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["panel"] == "projects"

    sent: list[Any] = []

    class Answer:
        def __enter__(self) -> "Answer":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"stored": "projects.json"}'

    def urlopen(request: Any, timeout: int) -> Answer:
        sent.append((request, timeout))
        return Answer()

    monkeypatch.setattr(projects.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("JIKIDO_URL", "https://start.example.com/")
    monkeypatch.setenv("JIKIDO_PUSH_TOKEN", "t")
    assert projects.main([status]) == 0
    request, timeout = sent[0]
    assert request.full_url == "https://start.example.com/push/panel/projects"
    assert request.get_header("Authorization") == "Bearer t" and timeout == 10
    assert json.loads(request.data)["lines"][0]["key"] == "garden"
    assert "projects.json" in capsys.readouterr().out


def test_the_example_dataset_shows_its_panel(settings: Settings) -> None:
    settings.data_dir.mkdir(parents=True)
    shutil.copy(EXAMPLES / "page.yaml", settings.data_dir / "page.yaml")
    client = make_client(settings)
    body = json.loads((EXAMPLES / "panels" / "projects.json").read_text())
    push(client, body)
    html = client.get("/").text
    assert '<p class="notice">' not in html
    assert shown_keys(panel_html(html)) == ["garden", "orchard", "pond", "shed"]
    assert sys.modules.get("projects_plugin") is None
