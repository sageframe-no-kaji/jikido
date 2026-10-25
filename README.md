# 直堂 Jikidō

*The one page you look at every day, which stays quiet until something needs you.*

> **[The author's plain-language explanation goes here. Pending.]**

**Status:** In design as of 2026-10-25. The architecture is committed and no code exists yet. The
build starts with the page and the type-to-launch bar. Version 1.0 replaces the author's current
start page as the browser home page.

---

## What's Broken

I run plenty of monitoring, and I still miss machines that are down, services that are down, and
backups that did not run.

The tools are not missing. Uptime Kuma has twenty-two monitors with Telegram attached, and two of
my hosts sat red for weeks with nobody acting on it. Every alert looks the same: a pending reboot
is as red as a dead service, so I stopped reading them. More alerting is not the fix. Placement is.

The one surface I look at dozens of times a day is the browser's start page. Today that is Flame,
which does one thing very well: type three letters and it opens the service. Everything else about
it fails. Its service list is a second, hand-fed copy of what my reverse proxy already declares,
and it drifts the day I stop fixing it by hand. It knows nothing: no up, no down, no backup that
did not run. It cannot reach my own search engines. And my tasks are in Trello, in Reminders, on
paper, and in a kanban I never open.

## What Jikidō Does

**Type to go anywhere.** The page opens with the cursor in the bar. Typing filters your services
and bookmarks; Enter opens the top match. The order is fixed (exact name, then names that start
with what you typed, then names that contain it), so `ama` lands in the same place every time.
With no match, Enter searches your own SearXNG. Anything starting with `!` goes straight to
SearXNG's bangs: `!sist falcon` searches your files through sist2.

**Your services, arranged by you.** Services and bookmarks sit in groups you pick by checkbox,
each with an icon (Material Design Icons, or your own) and its host in lighter text. In edit mode
you add, remove and drag panes around a fixed grid. Outside edit mode nothing moves.

**Quiet until something is wrong.** There are three states and only two of them show.

- **Nothing.** On a good day the page is your services, your lists, and the header.
- **Yellow** is maintenance: a pending reboot, stale updates, a reporter that has gone silent.
  The name turns yellow and a maintenance pane lists what to do.
- **Red** is act now. The name turns red where it sits, without moving. A pane above everything
  says what is wrong, since when, and what to do. When it is fixed, the pane is gone.

There is no green. A healthy service is plain text.

**Lists you can edit anywhere.** Your tasks are a markdown checklist, `tasks.md`. Each section is
a list on the page. Add, tick, edit and reorder on the page or in any text editor; neither
overwrites a change the other made. Items marked daily come back unticked each morning, ticked
one-offs clear, and unfinished ones carry over. Other tools can add generated items, which show in
a different tone and cannot be ticked.

**Anything can report to it.** A script on any machine sends a report with one `curl` line: what
it is about, ok, warn or fail, what is wrong, and what to do. Jikidō turns warn into yellow and
fail into red. A reporter that stops reporting turns yellow on its own, so silence is visible.

**It reads what you already run.** A built-in checker asks every service whether it answers and
pings every host. If you run Komodo, Jikidō reads it to say *why*: the container exited at 14:01.
If you run Uptime Kuma, Jikidō shows its monitors. Both are optional.

**It serves the pages you generate.** Push a set of static HTML pages (an inventory, a rack map)
and Jikidō serves them, with their links to each other intact.

**A header that stays the same.** A greeting that follows the time of day, the date (click it to
open your calendar), the weather, your logo, and, if you want it, one message a day from a list
you keep. The default list is Zen kōans.

## What Using It Looks Like

You open a tab. The cursor is in the bar. You type `pap` and Enter, and Paperless opens. You type
`budget spreadsheet` and Enter, and your SearXNG returns results.

Later, a container stops. Within a minute its name turns red in its group, and a pane appears at
the top: *diary: not answering since 14:02 · container exited at 14:01 · open in Komodo.* You
restart it. On the next refresh the red is gone, the pane is gone, and the page is quiet again.

## What Jikidō Is Not

- **Not the source of truth.** It reads your inventory and never writes it. Everything Jikidō
  writes lives in its own data folder.
- **Not a monitoring stack.** Uptime Kuma and Komodo keep their jobs. Jikidō puts their results
  where you will see them.
- **Not a control plane.** No start, stop, restart or deploy buttons. It links to the tool that
  does that.
- **Not a dashboard.** No CPU graphs, no torrent widgets, no RSS, no history. A pane that shows
  something on a good day gets cut.
- **Not public.** It is built for a LAN and a VPN. One simple password guards edits; that is not
  internet-grade security and is not meant to be.
- **Not configurable into anything.** It is opinionated, and it works for people who share the
  taste.

## How Jikidō Differs

Homepage, Homarr and Glance are the established self-hosted start pages. All three do launcher,
status and widgets from YAML, and they are good at it. Glance's custom-API widget is the same
mechanism as a Jikidō report pane, and Homepage's quick-launch is close to type-to-launch.

What they share is a stance: everything at once, every widget showing something all the time, and
a service list each one keeps for itself. Jikidō's stance is the opposite: nothing shows unless it
needs you, red means act now and says how, and the service list comes from the inventory you
already keep. That is a matter of taste, stated openly. Jikidō exists because of it.

## Naming

直堂 *jikidō* is the monk on duty in a Zen meditation hall, who keeps the hall in order and stays
out of the way. The rest of the homelab is named in the same temple vocabulary.

## Where Jikidō Sits

Jikidō is part of Sageframe, the author's homelab and the tools built to run it.

- **The inventory**, a YAML source of truth kept in git, owns every host and service. Jikidō reads
  it; a git hook pushes it on commit.
- **sage-zfs** verifies that backups happened. It reports to Jikidō.
- A project tracker derives the state of a body of work from its documents. Each project's next step
  appears as a generated item in Jikidō's lists.
- **The [Ho System](https://github.com/sageframe-no-kaji/ho-system)** is the method Jikidō is
  built under.

## How It Works

Jikidō is one small Python service in one container. It builds the page on the server and
refreshes each pane every thirty seconds; the only thing that runs in your browser is the typing
filter, so typing never waits on the network. Other machines push to it: your inventory, your
generated pages, reports from scripts. Meanwhile, its own checker and readers poll your services,
Komodo and Kuma. Everything ends up as one current state per service or host: ok, yellow or red.
Everything Jikidō knows, it keeps in one data folder you can snapshot.

## Architecture

Five parts, by what you experience:

| Part | Does |
|---|---|
| **The bar** | turns three typed letters into a destination; falls through to SearXNG |
| **The page** | header, act-now pane, the grid of panes, edit mode |
| **The lists** | `tasks.md`: add, tick, edit, daily reset |
| **The watch** | checker, Komodo reader, Kuma reader, pushed reports → ok / yellow / red |
| **The intake** | accepts pushes, validates them, keeps the last good copy |

Full breakdown, data folder layout and report format: [docs/architecture.md](docs/architecture.md).

## Tech Stack

| | |
|---|---|
| Language | Python 3.12+, uv |
| Server | FastAPI |
| Pages | Jinja2, server-rendered |
| Refresh | HTMX |
| In-browser | Alpine.js |
| Icons | Material Design Icons, plus your own |
| Weather | Open-Meteo (free, no key) |
| Search | SearXNG (yours), optionally with sist2 |
| Deployment | Docker |

## Current State

| Now | Next | Later |
|---|---|---|
| Seed and system design complete. No code. | Scaffold and deployment shell; then the page, the bar, the header and the inventory intake. | Edit mode and panes; lists; the checker and act-now; reports; Komodo and Kuma readers; generated items. **v1.0** when the old start page is retired. Public release after. |

## What's Ahead

**Backups you can trust.** sage-zfs becomes a reporter. A backup that did not run is a red line
with the dataset and what to do. A backup check that stopped reporting is a yellow line.

**Search from the address bar.** The page already accepts `?q=`, so the browser's address bar can
use Jikidō as its search engine. Safari needs an extension for that; other browsers do not.

**Start without an inventory.** Services can be defined directly in the page's config file, for
someone with no YAML inventory to push.

**A household view.** A second layout for other people in the house, if it is ever wanted.

**The data format, published.** The sample inventory that ships with Jikidō is generated from the
author's real one by redaction, so it is the real shape. The next step is a documented schema per
inventory file and an agent prompt that drafts someone's YAML from their reverse-proxy config,
SSH config and DHCP leases. The organising half may be worth more to others than the page.

## Deployment

*Not yet. Instructions will appear here as the v1 components ship.*

The shape: one container, one data folder mounted into it (snapshot it), a reverse proxy in front
that only your LAN and your VPN can reach, and secrets in a `.env` file beside the compose file.

## Configuration

*Formats settle as v1 ships.* The files Jikidō uses:

| File | Holds | Edited by |
|---|---|---|
| `page.yaml` | header settings, panes and their order, groups, icons, bookmarks, dismissed items | the page (edit mode) or by hand |
| `tasks.md` | your lists, one per `##` section | the page or by hand |
| `messages.txt` | the daily messages, separated by `---` | the page or by hand |
| `icons/` | your own icons, SVG or PNG | the page or by hand |
| `.env` | edit password, push token, Komodo and Kuma keys | by hand only |

## Usage

*Not yet.* Once running, other machines talk to Jikidō through one endpoint family:

```text
POST /push/<kind>/<name>      kind: inventory · report · pages      (token required)
```

## Requirements

- A Docker host on your network
- A reverse proxy your LAN or VPN can reach
- Optional: SearXNG, sist2, Komodo, Uptime Kuma
- Optional: a YAML inventory of your hosts and services

## Operations

*Not yet.* Everything Jikidō knows lives in its data folder; snapshot that and you can rebuild it.
If the host Jikidō runs on, or the proxy in front of it, is down, the page does not load. That
failure is the signal.

## Development

*Not yet.* Python with uv, ruff, mypy in strict mode, pytest, and a 90% coverage floor enforced
before every commit.

## License

MIT, at public release. The repository stays private until the engine and the author's own data
are cleanly separate. Before then, the default messages are checked so that every shipped entry
can be redistributed.

---

*Built by Andrew Todd Marcus as part of Sageframe. Last meaningful update: 2026-10-25.*
