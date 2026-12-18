"""Generated items (ho-10): a list widget shows the ok entries with an action from the
reporters page.yaml names for it. They are read only and never written into tasks.md."""

import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from jikido import lists
from jikido.app import create_app
from jikido.config import Settings
from jikido.page import parse
from jikido.reports import Report, ReportStore, Saved, generated

from .conftest import AUTH

PASSWORD = "lists-password"
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"

PAGE = """\
header:
  timezone: Europe/London
lists:
  reporters:
    sageframe-next: [state-memory, extra]
"""

TASKS = """\
## Today
- [ ] stretch #daily

## Sageframe next
- [ ] write the README
  - [ ] the install section
- [x] all done
"""


def entry(subject: str, state: str = "ok", action: str = "", problem: str = "") -> dict[str, str]:
    return {"subject": subject, "state": state, "action": action, "problem": problem}


def report(name: str, *entries: dict[str, str]) -> dict[str, Any]:
    return {"reporter": name, "expected_every": 3600, "entries": list(entries)}


STATE_MEMORY = report(
    "state-memory",
    entry("project:orchard", action="Orchard: prune the old trees"),
    entry("project:quiet"),  # ok with no action: no item
    entry("project:pond", "warn", "clear the pump", "blocked"),  # not ok: not an item
    entry("project:attic", action="Attic: sort <b>the boxes</b>"),
)


def saved(name: str, *actions: str) -> Saved:
    found = Report.model_validate(
        report(name, *(entry(f"project:p{i}", action=a) for i, a in enumerate(actions)))
    )
    at = datetime(2026, 11, 5, tzinfo=UTC)
    return Saved(report=found, received=at, since={e.subject: at for e in found.entries})


def test_generated_takes_ok_entries_with_an_action_in_order() -> None:
    first = Saved(
        report=Report.model_validate(STATE_MEMORY),
        received=datetime(2026, 11, 5, tzinfo=UTC),
        since={e["subject"]: datetime(2026, 11, 5, tzinfo=UTC) for e in STATE_MEMORY["entries"]},
    )
    assert generated([first], ["state-memory"]) == [
        "Orchard: prune the old trees",
        "Attic: sort <b>the boxes</b>",
    ]
    # Several reporters follow the order page.yaml names them in; an absent one gives nothing.
    reports = [saved("b", "b1"), saved("a", "a1", "a2")]
    assert generated(reports, ["a", "missing", "b"]) == ["a1", "a2", "b1"]
    assert generated(reports, ["missing"]) == []


def test_page_yaml_takes_the_mapping() -> None:
    page = parse(PAGE)
    assert page.lists.reporters == {"sageframe-next": ["state-memory", "extra"]}
    assert page.lists.reset == "04:00"
    assert parse("").lists.reporters == {}


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("lists: {reporters: {Sageframe: [a]}}", "is not a list key"),
        ("lists: {reporters: {today: []}}", "names no reporter"),
        ("lists: {reporters: {today: [Bad Name]}}", "is not a reporter name"),
        ("lists: {reporters: {today: [a, a]}}", "more than once"),
        ("lists: {reporters: {today: a}}", "valid list"),
        ("lists: {generated: {today: [a]}}", "Extra inputs are not permitted"),
    ],
)
def test_page_yaml_refuses_a_bad_mapping(text: str, problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        parse(text)


@pytest.fixture
def data(settings: Settings) -> Path:
    settings.data_dir.mkdir(parents=True)
    (settings.data_dir / "page.yaml").write_text(PAGE)
    (settings.data_dir / "tasks.md").write_text(TASKS)
    return settings.data_dir


def make_client(settings: Settings, signed_in: bool) -> TestClient:
    editable = Settings(settings.data_dir, settings.push_token, edit_password=PASSWORD)
    client = TestClient(create_app(editable), base_url="https://testserver")
    if signed_in:
        assert client.post("/session", json={"password": PASSWORD}).status_code == 204
    return client


def push(client: TestClient, body: dict[str, Any]) -> None:
    response = client.post(f"/push/report/{body['reporter']}", json=body, headers=AUTH)
    assert response.status_code == 200, response.text


def widget(html: str, title: str) -> str:
    return html.split(f'aria-label="List: {title}"', 1)[1].split("</section>")[0]


def made(html: str) -> list[str]:
    """The generated items in one widget, in order."""
    if '<ul class="generated"' not in html:
        return []
    block = html.split('<ul class="generated"', 1)[1].split("</ul>")[0]
    return re.findall(r'<li title="[^"]*">(.*?)</li>', block)


ORCHARD = "Orchard: prune the old trees"
ATTIC = "Attic: sort &lt;b&gt;the boxes&lt;/b&gt;"


@pytest.mark.parametrize("signed_in", [False, True])
def test_the_list_shows_its_generated_items(
    settings: Settings, data: Path, signed_in: bool
) -> None:
    client = make_client(settings, signed_in)
    push(client, STATE_MEMORY)
    right = client.get("/partials/side/right").text
    next_up = widget(right, "Sageframe next")
    assert 'data-widget="list:sageframe-next"' in next_up
    assert made(next_up) == [ORCHARD, ATTIC]  # escaped, as sent
    assert f'title="{ATTIC}"' in next_up  # the whole text, when two lines cut it short
    assert made(widget(right, "Today")) == []
    # Below the hand-written items, outside them: nothing there ticks, edits or drags.
    generated_block = next_up.split('<ul class="generated"', 1)[1].split("</ul>")[0]
    assert "data-pos" not in generated_block and 'class="item' not in generated_block
    assert "tick" not in generated_block and "data-raw" not in generated_block
    assert next_up.index('class="items"') < next_up.index('class="generated"')
    if signed_in:
        assert next_up.index('class="generated"') < next_up.index('class="add-row"')
    # The full page draws them as the partial does.
    assert made(widget(client.get("/").text, "Sageframe next")) == [ORCHARD, ATTIC]
    # The warning stays where it was, and is not an item too.
    assert "blocked" in client.get("/partials/side/left").text
    assert "clear the pump" not in next_up and "project:quiet" not in right
    assert (data / "tasks.md").read_text() == TASKS


def test_a_list_with_nothing_unticked_still_shows_them(settings: Settings, data: Path) -> None:
    (data / "tasks.md").write_text("## Sageframe next\n- [x] all done\n")
    client = make_client(settings, signed_in=False)
    push(client, STATE_MEMORY)
    next_up = widget(client.get("/partials/side/right").text, "Sageframe next")
    assert 'class="items"' not in next_up and made(next_up) == [ORCHARD, ATTIC]


def test_a_changed_report_changes_the_items(settings: Settings, data: Path) -> None:
    client = make_client(settings, signed_in=False)
    push(client, STATE_MEMORY)
    push(
        client,
        report("state-memory", entry("project:orchard", action="Orchard: order the netting")),
    )
    push(client, report("extra", entry("project:shed", action="Shed: the gutter")))
    right = client.get("/partials/side/right").text
    assert made(widget(right, "Sageframe next")) == [
        "Orchard: order the netting",
        "Shed: the gutter",
    ]
    push(client, report("state-memory"))  # an empty report clears its items
    assert made(widget(client.get("/partials/side/right").text, "Sageframe next")) == [
        "Shed: the gutter"
    ]


def test_a_silent_reporter_keeps_its_items(settings: Settings, data: Path) -> None:
    client = make_client(settings, signed_in=False)
    old = datetime.now(UTC) - timedelta(hours=3)  # more than twice its hour
    ReportStore(data).save(Report.model_validate(STATE_MEMORY), old)
    assert made(widget(client.get("/partials/side/right").text, "Sageframe next")) == [
        ORCHARD,
        ATTIC,
    ]
    assert "no report received" in client.get("/partials/side/left").text


def test_every_list_action_leaves_them_and_tasks_md_alone(settings: Settings, data: Path) -> None:
    client = make_client(settings, signed_in=True)
    push(client, STATE_MEMORY)
    path = data / "tasks.md"

    def act(action: str, **body: object) -> str:
        sent = lists.fingerprint(path.read_bytes())
        response: httpx.Response = client.post(
            f"/lists/item/{action}", json={"fingerprint": sent, **body}
        )
        assert response.status_code == 200, response.text
        assert made(widget(response.text, "Sageframe next")) == [ORCHARD, ATTIC]
        return path.read_text()

    key = "sageframe-next"
    assert act("add", key=key, text="new") == TASKS + "- [ ] new\n"
    assert act("move", key=key, pos=2, to=0).startswith(
        "## Today\n- [ ] stretch #daily\n\n## Sageframe next\n- [ ] new\n"
    )
    assert act("tick", key=key, pos=0).count("- [x] new") == 1
    assert act("tick", key=key, pos=0, done=False).count("- [ ] new") == 1
    assert "- [ ] newer" in act("edit", key=key, pos=0, text="newer")
    assert "- [ ] write the README\n  - [ ] the install section\n- [ ] newer\n" in act(
        "move", key=key, pos=0, to=1
    )
    assert "  - [ ] the install section\n  - [ ] newer\n" in act(
        "indent", key=key, pos=1, text="newer"
    )
    assert "  - [ ] the install section\n- [ ] newer\n" in act("outdent", key=key, pos=0, sub=1)
    assert act("delete", key=key, pos=1) == TASKS
    assert act("new-list", key="", text="Later").endswith("## Later\n")
    text = path.read_text()
    assert "Orchard" not in text and "Attic" not in text


def test_a_mapping_to_a_list_tasks_md_lacks(settings: Settings, data: Path) -> None:
    client = make_client(settings, signed_in=False)
    (data / "tasks.md").write_text("## Today\n- [ ] stretch\n")
    notice = "lists.reporters names sageframe-next, which tasks.md does not have"
    assert notice in client.get("/").text and notice in client.get("/partials/grid").text
    assert '<ul class="generated"' not in client.get("/partials/side/right").text
    # With no tasks.md, or one that cannot be read, the lists are not in use: no notice of it.
    (data / "tasks.md").unlink()
    assert notice not in client.get("/").text
    (data / "tasks.md").write_bytes(b"\xff\xfe")
    page = client.get("/").text
    assert notice not in page and "tasks.md" in page


def test_the_example_reporter(settings: Settings) -> None:
    data = settings.data_dir
    data.mkdir(parents=True)
    for name in ("page.yaml", "tasks.md"):
        shutil.copy(EXAMPLES / name, data / name)
    client = TestClient(create_app(settings))
    body = (EXAMPLES / "reports" / "projects.json").read_bytes()
    response = client.post("/push/report/projects", content=body, headers=AUTH)
    assert response.status_code == 200, response.text
    next_up = widget(client.get("/partials/side/right").text, "Sageframe next")
    assert made(next_up) == [
        "Garden: plan the spring beds",
        "Shed: order the roof felt, then fit the gutter",
    ]
    assert (data / "tasks.md").read_bytes() == (EXAMPLES / "tasks.md").read_bytes()
