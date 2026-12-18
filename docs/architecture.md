# Jikidō — Architecture

One Python service in one container serves the start page, checks configured
services and hosts, runs the checklist reset and accepts pushes from trusted senders.
It writes all persistent application data to a single mounted folder.

```text
Browser on LAN or VPN  ──►  Jikidō  ◄──  trusted senders with a push token
     │                        │
     │                        ├──► data folder
     │                        ├──► service URLs and host pings
     │                        └──► Open-Meteo if weather is enabled
     └──► go2rtc if camera feeds are enabled
```

Keep access on a trusted LAN or VPN. Reading the page, lists and camera configuration
requires no password. The shared edit password grants an editing session. A separate
token authorizes pushes of inventory, reports, panels and static pages.

## The parts

### The bar

The page loads the item list into the browser. As soon as you type, the bar appears
and filters locally. Enter opens the top match. Exact titles rank first, followed
by prefixes and then substrings. Ties sort alphabetically.

If configured, the search engine handles unmatched text and queries starting with
`!`. Input beginning with `@` searches only devices by title, kind or location.
Enter opens a matching URL or copies the address of a device with no URL when the
browser allows clipboard access. The server also accepts `?q=<text>` for use from
a browser's address bar.

### The page

- **Header.** Logo, greeting, calendar link, server-fetched weather and rotating messages.
- **Act now.** Lists red subjects with the problem, its start time and any suggested
  action. The widget appears on the left by default and disappears when clear.
- **Widget visibility.** An eye hides or restores one widget in this browser. The
  browser stores the choice locally. Act now retains a red eye, and a change to
  the set of problems reopens it. Folding a widget leaves the underlying state intact.
- **Grid.** Groups sit in columns. The user controls their placement and order.
  Side widgets move above and below the grid on narrow displays.
- **Cameras.** The optional [camera configuration](page.md#cameras) adds a shortcut
  above the first group's links outside edit mode. The server renders the feed
  list at `/cameras`. The browser obtains video or refreshed snapshots directly
  from go2rtc. Jikidō stores the configuration and never records video.
- **Pane types.**

  | Pane | Shows | Absent when |
  |---|---|---|
  | Group | services and bookmarks you picked, with icons | never; you remove it |
  | List | one section of `tasks.md`: its unticked items | never; an empty list shows its heading |
  | Maintenance | every yellow subject | nothing is yellow |
  | Report | one pushed report, less what act-now and Maintenance already show | it has nothing else to say |
  | Panel | one pushed panel: a title and lines to read, each with an optional link and tone | it has no line to show |
  | New services | unplaced inventory services | outside edit mode or nothing is waiting |

- **Colour on items.** Red and yellow colour the item's name in place. Nothing moves or animates.
  No green.
- **The menu.** A devices page (one table of the inventory's devices, sorted by where, present
  only when there are devices), the optional Cameras link, pushed page sets, and the pages you uploaded. With none of
  them, there is no menu. The lists' own page opens from an icon below the lists.
- **Pages from the menu.** In edit mode the menu always shows, with a + at its foot. The + takes
  one HTML file and asks for its menu name, filled with the page's `<title>`. The page goes into
  `docs/pages/`, the one set the page owns; an × beside each uploaded page removes it. Outside
  edit mode neither the + nor the × shows. An uploaded page is trusted as a pushed one is: served
  as written, scripts included, on Jikidō's own origin, with the edit password as the guard.
- **Edit mode.** Drag, add and remove groups, add links, choose icons, edit bookmarks,
  header settings, cameras and messages, and add or remove pages in the menu.
- **Panels.** A plugin on any machine pushes a titled panel of lines; nothing from it runs
  inside Jikidō. A line is clamped to two lines until tapped. In edit mode a line can be hidden,
  for as long as the plugin sends it unchanged; the hidden list is the page's, in the data
  folder. The contract and the producer's rules: [docs/panels.md](panels.md).
- **New services.** Place a service in a group or dismiss it. The dismissal uses a
  stable key so it survives restarts.

### The lists

Each `##` section of the Markdown checklist in `tasks.md` becomes a list widget on
the right by default. The Markdown icon below the lists opens the [whole file](lists.md)
for editing. The `/tasks.md` route serves the raw text.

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
| Checker | HTTP responses from configured service URLs and ping replies from hosts |
| Pushed reports | External findings and suggested actions |
| Pushed panels | A warning if a panel misses its declared schedule |

- **State over events.** Each source replaces its set of findings. Reports and panels
  persist across restarts. The checker rebuilds its in-memory state from fresh checks.
- **Severity.** Reports say ok, warn or fail. Warn is yellow and fail is red.
  Confirmed checker failures are red.
- **Silence.** A reporter or panel turns yellow after more than twice its declared interval.
- **Reports without checker targets.** Reported services and hosts participate even with
  their checks disabled. Other namespaced subjects appear without launcher tiles. Each
  rendering snapshots the checker and layers the saved reports over it, keeping collection
  separate from rendering. The [report contract](reports.md) specifies validation and timing.
- **What to do.** The action comes from the reporter, a note on the item or
  information about the host and container.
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
                       dismissals, camera settings                      — page + hand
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

Jikidō writes nowhere else. The edit password and push token live in a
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
in memory and starts again after restart. Each report replaces its previous set of entries.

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

Server-rendered Jinja2 templates put configuration, status and editing in one
process. HTMX refreshes the header, grid and side columns every thirty seconds.
Alpine.js handles typing and filtering locally so network latency does not slow
down a search.

The checker measures reachability from the container. Other machines can contribute
findings and panels through the push API without a checkout or access to Jikidō's
data directory. This lets each sender keep its own credentials and reach the
dashboard over the private network.
