# Pushed reports

Any machine can push its current state to `POST /push/report/<reporter>`, using
`Authorization: Bearer <JIKIDO_PUSH_TOKEN>`. A push replaces that reporter's whole
previous report. Send every current entry each time, including ok entries; leave
out a subject to remove it. Jikidō validates the complete body before replacing
the saved file, so a refused push leaves the previous report in use.

```json
{
  "reporter": "health-box",
  "title": "Host health",
  "expected_every": 300,
  "entries": [
    {
      "subject": "host:box",
      "state": "warn",
      "problem": "reboot pending",
      "action": "schedule a reboot",
      "link": "https://console.example.com/box"
    }
  ]
}
```

Send that document as `report.json`:

```sh
curl --fail-with-body --max-time 10 \
  -H "Authorization: Bearer $JIKIDO_PUSH_TOKEN" \
  -H 'Content-Type: application/json' \
  --data-binary @report.json https://start.example.com/push/report/health-box
```

| Field | Rule |
|---|---|
| `reporter` | Matches the URL name; 1–64 lowercase letters, digits, hyphens or underscores; begins with a letter or digit |
| `title` | Optional display title, 1–200 characters |
| `expected_every` | Integer seconds, from 1 to 2,678,400 (31 days); strings and booleans are refused |
| `entries` | Up to 1,000 entries; an empty list is a valid heartbeat and clears the previous entries |
| `subject` | A namespace and a nonempty key separated by `:`, up to 256 characters; no control characters |
| `state` | `ok`, `warn` or `fail` |
| `problem`, `action` | Plain text, up to 2,000 characters each; both required and nonblank for warn or fail; optional for ok |
| `link` | Optional absolute HTTP or HTTPS URL, up to 2,048 characters |

Unknown fields and repeated subjects are refused. The body limit is 1 MiB and
is enforced while reading. A successful push returns the stored filename, entry
count and server receipt time. Missing or wrong tokens return 401; pushes with
no configured token return 503; empty bodies return 400; over-limit bodies 413;
invalid documents 422, with the field or problem named.

## Subjects and the watch

`service:<key>` matches a service key in the inventory or `page.yaml`, even when
its checker is off. `host:<name>` matches the inventory or a page service's host:
a warning is the host's own Maintenance line and leaves its services alone; a
failure colours them red and collapses them into one act-now line for the host. Use a host failure only for a host that
is unavailable. A failed check of one component belongs to a separate subject,
such as `health:box/kernel` or `backup:home`, so it does not claim all services
on that host are down. Two or more `service:` failures with the same problem on one host that
is up share one act-now line, which names each service.

Other namespaces are accepted and appear without any launcher tile. This lets
backup and project reporters use the contract without editing the inventory.
Namespace names use lowercase letters, digits, hyphens and underscores and begin
with a letter. `reporter:` and `panel:` are reserved for Jikidō's silence findings. Bookmarks
remain unwatched. Subject keys match exactly, including case.

The checker and each reporter are separate current-state layers. An ok entry
cannot clear another source's failure. The worst severity wins, with the
earliest condition time breaking ties. An action from a finding at that severity
takes precedence over the item's note and host/container fallback. Action links
are links to inspect or act elsewhere; Jikidō has no control buttons.

## Receipt, since and silence

Jikidō stores one `reports/<reporter>.json` in its data folder, containing the
validated report, receipt time and condition times. Those times are server-owned;
the push document cannot supply `received` or `since`. Repeating the same state
and problem retains since, even if the action changes. A changed state or
problem starts since again. A restart reads this saved current state and retains
the times; there is no event history.

More than twice the declared interval without a report adds a yellow reporter
line showing the last receipt time. Existing warnings or failures remain visible.
A fresh push clears silence automatically. Silence is evaluated during each page
refresh, so it appears within the page's 30-second refresh interval after the
threshold. A corrupt stored file produces a named notice; push a fresh report to
repair it.

## Widgets

Act-now shows red subjects; maintenance shows yellow subjects. A report widget
shows the reporter's own non-ok entries that act-now and maintenance do not
already show, matched by title and problem; a line shown there is not repeated.
All disappear when they have nothing to say. Their titles, problems and actions
render as escaped text. Placement is configured under `widgets:` in
[page.yaml](page.md#widgets). All default to the left: act-now, maintenance,
then reports; `report:<name>` places just one reporter instead of the default set.

A yellow line can be dismissed with its × until midnight in the page's time zone,
by subject and problem; a different problem shows at once. Red cannot be
dismissed. See [page.yaml](page.md#dismissing-yellow).

## Producers

A host-health sender maps reboot and patch warnings to warn, component failures
to fail, and a healthy current check to ok. The sender remains responsible for
the problem and action. Backup software adapts its typed status judgments to
`backup:` subjects; its portable HTML or full operator report is not the push
document. A project reporter sends one `ok` entry per project, such as `project:garden`,
with what the project does next as its `action`. Named for a list under `lists: reporters:` in
`page.yaml`, those actions show as read-only items in that list
([generated items](lists.md#generated-items)). Lines to read rather than conditions, such as
each project's next step with a link and a tone, go in a [panel](panels.md) instead.
