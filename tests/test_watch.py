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
    assert picture.act_now == [Line("A", "answered 502", LATE, "on box", subject=service("a"))]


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
        Line("Z", "answered 500", EARLY, "", subject=service("z")),
        Line("box", "not answering ping", LATE, "2 services on it", subject=host("box")),
        Line("tiny", "not answering ping", LATE, "1 service on it", subject=host("tiny")),
    ]


def test_a_host_down_with_nothing_on_the_page() -> None:
    watch = Watch()
    watch.publish("checker", {host("box"): Finding("fail", "not answering ping", LATE)})
    assert watch.picture({}).act_now == [
        Line("box", "not answering ping", LATE, "", subject=host("box"))
    ]


def test_a_host_warning_stays_on_the_host() -> None:
    watch = Watch()
    watch.publish("report:health", {host("box"): Finding("warn", "reboot pending", EARLY)})
    picture = watch.picture({"a": item("a", on="box"), "b": item("b", on="box")})
    assert picture.states == {"a": "ok", "b": "ok"}
    assert picture.maintenance == [
        Line("box", "reboot pending", EARLY, "2 services on it", subject=host("box"), state="warn")
    ]
    watch.publish("checker", {host("box"): Finding("fail", "not answering ping", LATE)})
    assert watch.picture({"a": item("a", on="box")}).states == {"a": "fail"}


def test_quiet_drops_dismissed_warnings_only() -> None:
    watch = Watch()
    watch.publish(
        "report:health",
        {
            host("box"): Finding("warn", "reboot pending", EARLY),
            service("a"): Finding("warn", "slow", EARLY),
            service("b"): Finding("fail", "down", EARLY),
        },
    )
    quiet = watch.quiet({(host("box"), "reboot pending"), (service("b"), "down")})
    assert quiet.worst(host("box")) is None
    assert quiet.worst(service("a")) is not None  # not dismissed
    found = quiet.worst(service("b"))
    assert found is not None and found.state == "fail"  # red is never dismissed
    assert watch.worst(host("box")) is not None  # the original is untouched
    changed = Watch()
    changed.publish("r", {host("box"): Finding("warn", "disk 91% full", LATE)})
    assert changed.quiet({(host("box"), "reboot pending")}).worst(host("box")) is not None


def test_one_line_per_shared_problem() -> None:
    watch = Watch()
    watch.publish(
        "checker",
        {
            host("box"): Finding("ok", "", EARLY),
            service("a"): Finding("fail", "answered 530", LATE),
            service("b"): Finding("fail", "answered 530", EARLY),
            service("c"): Finding("fail", "answered 530", LATE),
            service("d"): Finding("fail", "could not connect", LATE),
            service("e"): Finding("fail", "answered 502", LATE),
            service("f"): Finding("fail", "answered 530", LATE),
            service("g"): Finding("fail", "answered 530", LATE),
        },
    )
    watched = {
        "a": item("a", "box", "a note"),
        "b": item("b", "box"),
        "c": item("c", "box"),
        "d": item("d", "box"),
        "e": item("e", "other"),
        "f": item("f", "other"),
        "g": item("g"),
    }
    picture = watch.picture(watched)
    assert set(picture.states.values()) == {"fail"}  # every member stays red in place
    members = tuple(
        Line(key.title(), "answered 530", since, note, subject=service(key))
        for key, since, note in (("a", LATE, "a note"), ("b", EARLY, ""), ("c", LATE, ""))
    )
    assert picture.act_now == [
        Line(
            "box",
            "3 services answered 530",
            EARLY,
            "A, B, C",
            subject=host("box"),
            members=members,
        ),
        Line("D", "could not connect", LATE, "", subject=service("d")),
        Line("E", "answered 502", LATE, "", subject=service("e")),
        Line("F", "answered 530", LATE, "", subject=service("f")),  # alone on its host
        Line("G", "answered 530", LATE, "", subject=service("g")),  # on no host
    ]


def test_a_host_down_wins_over_a_shared_problem() -> None:
    watch = Watch()
    watch.publish(
        "checker",
        {
            host("box"): Finding("fail", "not answering ping", LATE),
            service("a"): Finding("fail", "answered 530", LATE),
            service("b"): Finding("fail", "answered 530", LATE),
        },
    )
    picture = watch.picture({"a": item("a", "box"), "b": item("b", "box")})
    assert picture.act_now == [
        Line("box", "not answering ping", LATE, "2 services on it", subject=host("box"))
    ]


def test_yellow_is_not_grouped() -> None:
    watch = Watch()
    watch.publish(
        "report:updates",
        {
            service("a"): Finding("warn", "updates waiting", EARLY),
            service("b"): Finding("warn", "updates waiting", EARLY),
        },
    )
    picture = watch.picture({"a": item("a", "box"), "b": item("b", "box")})
    assert [line.title for line in picture.maintenance] == ["A", "B"]
    assert picture.act_now == []
