"""The watch: layers of findings, the worst state per subject, and act-now with host collapse."""

from datetime import UTC, datetime

from jikido.watch import Finding, Line, Watch, Watched, host, service

EARLY = datetime(2026, 10, 26, 14, 0, tzinfo=UTC)
LATE = datetime(2026, 10, 26, 14, 5, tzinfo=UTC)


def item(key: str, on: str | None = None, where: str = "") -> Watched:
    return Watched(key, key.title(), on, where)


def test_worst_across_layers() -> None:
    watch = Watch()
    assert watch.worst(service("a")) is None
    watch.publish("one", {service("a"): Finding("warn", "slow", EARLY)})
    watch.publish("two", {service("a"): Finding("fail", "down", LATE)})
    found = watch.worst(service("a"))
    assert found is not None and found.problem == "down"
    watch.publish("three", {service("a"): Finding("fail", "gone", EARLY)})
    found = watch.worst(service("a"))
    assert found is not None and found.problem == "gone"


def test_a_layer_is_replaced_whole() -> None:
    watch = Watch()
    watch.publish("checker", {service("a"): Finding("fail", "down", EARLY)})
    watch.publish("checker", {})
    assert watch.worst(service("a")) is None


def test_picture_states_and_lines() -> None:
    watch = Watch()
    watch.publish(
        "checker",
        {
            service("a"): Finding("fail", "answered 502", LATE),
            service("b"): Finding("warn", "slow", EARLY),
        },
    )
    picture = watch.picture({"a": item("a", where="on box"), "b": item("b"), "c": item("c")})
    assert picture.states == {"a": "fail", "b": "warn", "c": "ok"}
    assert picture.act_now == [Line("A", "answered 502", LATE, "on box")]


def test_a_host_down_collapses() -> None:
    watch = Watch()
    watch.publish(
        "checker",
        {
            host("box"): Finding("fail", "not answering ping", LATE),
            host("tiny"): Finding("fail", "not answering ping", LATE),
            host("fine"): Finding("ok", "", LATE),
            service("a"): Finding("fail", "could not connect", LATE),
            service("z"): Finding("fail", "answered 500", EARLY),
        },
    )
    watched = {
        "a": item("a", "box"),
        "b": item("b", "box"),
        "c": item("c", "tiny"),
        "d": item("d", "fine"),
        "z": item("z"),
    }
    picture = watch.picture(watched)
    assert picture.states == {"a": "fail", "b": "fail", "c": "fail", "d": "ok", "z": "fail"}
    assert picture.act_now == [
        Line("Z", "answered 500", EARLY, ""),
        Line("box", "not answering ping", LATE, "2 services on it"),
        Line("tiny", "not answering ping", LATE, "1 service on it"),
    ]


def test_a_host_down_with_nothing_on_the_page() -> None:
    watch = Watch()
    watch.publish("checker", {host("box"): Finding("fail", "not answering ping", LATE)})
    assert watch.picture({}).act_now == [Line("box", "not answering ping", LATE, "")]
