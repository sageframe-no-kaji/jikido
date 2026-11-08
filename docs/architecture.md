# Jikidō — Architecture

How Jikidō is built, for someone deciding whether to run it or contribute to it. The README says
what it does; this says how the parts fit.

The page, editing, intake, checker, pushed reports, Jikidō's own inventory format, devices, the
lists file, editing items from a list widget, generated items and pushed panels are built. The Komodo and Kuma
readers follow v1.0.

---

## The shape

One Python service in one container. It serves the page, accepts pushes from other machines, owns
the task lists, and runs the checker and readers itself. Everything it writes lives in one data
folder.

```text
        browser                                  other machines
           │                                          │
     reverse proxy (LAN / VPN only)                   │  POST /push/<kind>/<name>  (token)
           │                                          │
  ┌────────▼──────────────────────────────────────────▼──────────┐
  │  JIKIDŌ                                                       │
  │                                                               │
  │  THE BAR ─────── type → filter (in browser) → Enter → item    │
  │                  no match → SearXNG                           │
  │  THE PAGE ────── header · act-now pane · grid of panes        │
  │                  edit mode (password)                         │
  │  THE LISTS ───── tasks.md: add · tick · edit · daily reset    │
  │  THE WATCH ───── checker · Komodo reader · Kuma reader ·      │
  │                  pushed reports · staleness                   │
  │                  → one state per subject: ok / yellow / red   │
  │  THE INTAKE ──── validates pushes, keeps the last good copy   │
  │                                                               │
  │  data folder: page.yaml · tasks.md · messages.txt · icons/ ·  │
  │               inventory/ · reports/ · docs/ · dismissals      │
  └───────────────────────────────────────────────────────────────┘
       reads, never writes: Komodo API · Kuma /metrics · Open-Meteo
```

---

## The parts

### The bar

The page loads with the cursor in the bar and the full item list already in the page. Typing
filters in the browser with no request to the server. Enter opens the top match.

Matching is fixed: exact name, then name prefix, then substring, ties alphabetical. There is no
ranking by use. Enter opens the top match before you look at it, so the top match must not drift.

No match sends the text to SearXNG. Input beginning with `!` skips matching and goes to SearXNG
directly, so its bangs work. Input beginning with `@` asks for a device instead: only devices
match, by title and then by kind or where. Enter opens a device's URL, or copies its address when
it has none. Without `@` no device appears, so devices never move a top match. The page also
accepts `?q=<text>` and runs the same rule, which lets a browser's address bar use Jikidō as its
search engine.

### The page

- **Header.** Logo, greeting by time of day, date (links to a calendar you set), weather from
  Open-Meteo fetched by the server, and an optional daily message. The header is the same every
  day; the quiet rule applies to status, not to it.
- **Act-now pane.** A box in a widget column beside the grid, the left by default. Cannot be
  hidden or dismissed. Lists every red subject with what is wrong, since when and what to do.
  Absent when empty.
- **The grid.** Jikidō sets the columns, spacing and type. You choose which panes go where and in
  what order. Panes snap into columns; there is no free placement.
- **Pane types.**

  | Pane | Shows | Absent when |
  |---|---|---|
  | Group | services and bookmarks you picked, each with icon and host | never; you remove it |
  | List | one section of `tasks.md`: its unticked items | never; an empty list shows its heading |
  | Maintenance | every yellow subject | nothing is yellow |
  | Report | one pushed report, less what act-now and Maintenance already show | it has nothing else to say |
  | Panel | one pushed panel: a title and lines to read, each with an optional link and tone | it has no line to show |
  | New services | inventory services not yet placed; running stacks Komodo sees that no inventory row names | nothing is waiting |

- **Colour on items.** Red and yellow colour the item's name in place. Nothing moves or animates.
  No green.
- **The menu.** A devices page (one table of the inventory's devices, sorted by where, present
  only when there are devices), your pushed page sets, and the pages you uploaded. With none of
  them, there is no menu. The lists' own page opens from an icon below the lists.
- **Pages from the menu.** In edit mode the menu always shows, with a + at its foot. The + takes
  one HTML file and asks for its menu name, filled with the page's `<title>`. The page goes into
  `docs/pages/`, the one set the page owns; an × beside each uploaded page removes it. Outside
  edit mode neither the + nor the × shows. An uploaded page is trusted as a pushed one is: served
  as written, scripts included, on Jikidō's own origin, with the edit password as the guard.
- **Edit mode.** A toggle. Drag, add and remove panes, pick group members by checkbox, choose
  icons, edit bookmarks, header settings and messages, add and remove pages in the menu.
- **Panels.** A plugin on any machine pushes a titled panel of lines; nothing from it runs
  inside Jikidō. A line is clamped to two lines until tapped. In edit mode a line can be hidden,
  for as long as the plugin sends it unchanged; the hidden list is the page's, in the data
  folder. The contract and the producer's rules: [docs/panels.md](panels.md).
- **New services.** Each entry can be placed in a group or dismissed. Dismissals are stored by a
  stable key, so they survive restarts. A stack with no inventory row can only be dismissed; to
  add it, add it to your inventory, and it comes back as an unplaced service.

### The lists

`tasks.md` is a markdown checklist in the data folder; each `##` section is one list widget,
on the right by default. The page and any text editor are both editors: the Lists page in the
menu opens the whole file as markdown, and `/tasks.md` serves it as it is. The format, the page
and the reset: [docs/lists.md](lists.md).

- **Every line kept.** The parser keeps every line, so an unchanged file writes back byte for
  byte and a write changes only the lines it means to.
- **No lost edits.** Every write from the page carries a fingerprint of the file as the page
  read it. If the file has changed since, the write is refused and what was typed is kept.
- **Daily reset.** At 04:00 on the page's clock: items marked `#daily` return unticked, ticked
  one-offs are removed, unticked one-offs carry over. The last reset is recorded beside the
  file, so a reset missed while the service was down runs once on start.
- **Generated items.** `page.yaml` names the reporters whose reports feed a list; each `ok`
  entry with an action is an item. They render in a quieter tone, cannot be ticked, edited or
  dragged, and are not written into `tasks.md`.

### The watch

Every source becomes one current state per subject (a service, a host, a reporter):

| State | Shows as |
|---|---|
| ok | a grey dot on a watched item; no status widget |
| yellow | yellow name, line in the maintenance pane |
| red | red name, line in the act-now pane |

| Source | Gives |
|---|---|
| Checker (built in) | does each service answer through the proxy; does each host answer a ping |
| Komodo reader (optional) | container and stack state, server reachability: the *why* |
| Kuma reader (optional) | up and down of Kuma monitors |
| Pushed reports | whatever the reporter knows, with its own action |

- **State over events.** Every source is current state, refreshed on a schedule. A restart loses
  nothing.
- **Severity.** Reports say ok, warn or fail; warn is yellow, fail is red. Checker failures are
  red. Kuma down is red; Kuma monitors covered by a direct reporter can be skipped so nothing
  appears twice.
- **Silence.** A reporter that misses twice its declared interval turns yellow.
- **Reports without checker targets.** Reported services and hosts participate even with
  their checks disabled. Other namespaced subjects appear without launcher tiles. Each
  rendering snapshots the checker and layers the saved reports over it, keeping collection
  separate from rendering. The [report contract](reports.md) specifies validation and timing.
- **What to do.** Jikidō does not diagnose. The action line comes from the reporter's own action,
  else a note you wrote on the item, else a where-to-look line built from the host, container and
  a link to it in Komodo or Dozzle.
- **Host down.** Every service on an unreachable host turns red in place; act-now shows one line
  for the host. A host's warning, such as a pending reboot, stays on the host's own line in
  Maintenance; its services keep their grey dots.
- **A shared problem.** When a host is up and two or more of its services fail with the same
  problem, such as a tunnel answering 530 for all of them, act-now shows one line: the host, the
  count and the problem, and every service by name. Each service stays red in place. A different
  problem keeps its own line. Yellow is not grouped.
- **Said once.** A report pane leaves out what act-now and Maintenance already show, including a
  service already named in a shared problem's line.
- **Dismissing yellow.** An × on a yellow line hides it until midnight, by subject and problem.
  Red cannot be dismissed.

### The intake

`POST /push/<kind>/<name>`, with a token.

| Kind | Carries | Used for |
|---|---|---|
| `inventory` | `services`, `hosts` or `devices`, in Jikidō's own format ([inventory](inventory.md)); any other file or field is refused | the items on the page, the checker's targets, the devices page and `@` |
| `report` | a report document | yellow and red, report panes, generated list items |
| `panel` | a panel document ([panels](panels.md)) | a panel widget; yellow when it declares an interval and misses it |
| `pages` | a set of static HTML pages with their paths; any set name but `pages`, which is the page's own | served read-only under `/docs/`, links intact |

Every push is validated. A bad push is refused with a reason and the last good copy stays in use.
Jikidō always starts from its data folder, so it works when every sender is unavailable.

---

## Data

### The data folder

```text
data/
  page.yaml            header, panes and order, groups, icons, bookmarks, notes,
                       dismissed, Kuma skip list                      — page + hand
  tasks.md             lists, one per ## section                      — page + hand
  messages.txt         daily messages                                 — page + hand
  icons/               your own icons, SVG or PNG                     — page + hand
  inventory/           last good services.yaml, hosts.yaml and
                       devices.yaml                                   — intake only
  reports/<name>.json  last good report per reporter, time received   — intake only
  panels/<name>.json   last good panel, time received                 — intake only
  panels-hidden.json   panel lines hidden in edit mode                — the page
  dismissed-yellow.json  yellow lines dismissed until midnight         — the page
  lists-reset.json     when the lists last reset                      — the service
  docs/<set>/          pushed static pages, one folder per set        — intake only
  docs/pages/          pages uploaded from the menu, and .names.json:
                       their menu names by file name                  — the page
```

Jikidō writes nowhere else. Secrets (edit password, push token, Komodo and Kuma keys) live in a
`.env` beside the compose file, never in the data folder.

### Inventory and page

Jikidō owns both formats and publishes them: [`page.yaml`](page.md) and the
[inventory](inventory.md). Each takes only the fields Jikidō acts on and refuses anything else,
so a change in what feeds it fails at the push and is never quietly misread. Whatever records you
keep, a script on your side translates them into the inventory format before the push; Jikidō
never learns their shape. `examples/` in the repository holds a page and an inventory in both.

The inventory says what a service is: its host, its name, its container, whether to check it,
whether it opens. It lists the hosts to ping and the devices on the network. `page.yaml` says how
things appear: which pane, what order, which icon, what note. Groups exist only on the page.
Bookmarks are not inventory and live in `page.yaml`.

`page.yaml` stands alone. It can define services, with a URL and an optional check, and the hosts
they run on, with their addresses, for someone with no inventory to push. A host down turns its
services red whichever file declared them.

### A report

| Field | Meaning |
|---|---|
| reporter | who sent it |
| expected_every | positive integer seconds until the next report is expected |
| entries | each: **subject** (service or host name), **state** (ok / warn / fail), **problem**, **action**, optional **link** |
| received | set by Jikidō |

The push contains `reporter`, `expected_every`, `entries` and an optional `title`.
Receipt and condition times live in a server-owned envelope on disk. An unchanged state
and problem retain since across pushes and restart; a changed condition starts it again.
Reporter silence adds yellow without clearing a last known failure. Checker since remains
in memory and starts again after restart. Reports replace their whole current set rather
than append events.

### `tasks.md`

```markdown
## Today
- [ ] stretch #daily
- [ ] call the plumber

## Projects next
- [ ] write the README
```

### `messages.txt`

Entries separated by a line of `---`. A last line beginning `— ` is the attribution.

---

## Why it is built this way

**A small service, not a static page.** A push API, panes arranged from the page, editable lists
with a daily reset, and reporters on other machines are all writes. One process is simpler to run
than a static site, a sidecar API and a timer.

**Server-rendered, with HTMX.** The server is the only thing that knows state; panes are Jinja2
templates refreshed every thirty seconds. Typing is the one thing that must not wait on the
network, so the filter runs in the browser with Alpine.js.

**Python.** Distribution is a Docker image whatever the language, which removes the usual case
for a single binary. Python carries the strictest verification stack the author runs: ruff, mypy
strict, pytest, 90% coverage.

**Three sources for state.** The checker tests the path the user actually takes and covers what
is not in Docker. Komodo explains container failures. Kuma holds push monitors the others cannot
see. Only the checker is required.

**Push, not webhook or pull.** A webhook from a git host needs Jikidō reachable from the internet,
which it never is. Pulling needs a checkout and credentials on the Jikidō host. Pushing uses the
same intake as everything else.

**Polling state, not receiving alerts.** Current state survives restarts. Event streams do not.
