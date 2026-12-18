# 直堂 Jikidō

*A self-hosted browser start page. Type to launch, search your own engines, keep your lists. Quiet until something needs you.*

> Jikidō is a start page for a homelab. The page opens with the cursor in a search bar: type a few letters and press Return to open a service or bookmark, or type anything else to search your SearXNG. Below the bar are your services in groups you arrange, and your task lists. Jikidō checks every service and host, reads Komodo and Uptime Kuma if you run them, and accepts reports from scripts on other machines. When everything is fine it shows nothing about status. When something needs maintenance its name turns yellow. When something is down its name turns red, and a pane at the top says what is wrong and what to do.

**Status:** In development as of November 2026. The intake, page, bar, password-protected editing, icons, checker, pushed reports, Jikidō's own inventory format and devices are built and deployed. The lists are built: the file, its page, its daily reset, items and sub-items changed from a widget, and generated items from pushed reports; v1.0 acceptance is next; the Komodo and Kuma readers follow v1.0.

## What Jikidō does

- **Type to launch.** The cursor starts in the bar. Typing filters services and bookmarks in the browser; Return opens the top match. Matching is fixed: exact name, then prefix, then substring. No match searches SearXNG. Input starting with `!` goes straight to SearXNG, so its bangs work. Input starting with `@` finds a device on your network by name, kind or where it is: `@printer`, `@garage`.
- **Address-bar search.** `?q=<text>` runs the same rule, so a browser can use Jikidō as its search engine.
- **Groups.** Services and bookmarks in groups you pick by checkbox. Each item shows an icon and its host in lighter text.
- **Panes on a grid.** Groups, lists and report panes sit in fixed columns. Edit mode adds, removes and drags them. Outside edit mode nothing moves.
- **Icons.** Material Design Icons, bundled, and your own SVG or PNG files. A picker searches both.
- **Three states.** A watched item has a grey dot when ok. Yellow is maintenance: a pending reboot, stale updates, a reporter gone silent; listed in a maintenance pane, where an × hides a line until midnight. Red is act now: the dot and name turn red in place, and a box beside the grid says what is wrong, since when, and what to do. There is no green.
- **Host down.** Every service on an unreachable host turns red; the act-now pane shows one line for the host. When the host is up but several of its services fail the same way, they share one line too, naming each service.
- **Checker.** Built in. Requests every checked service through your reverse proxy and pings every host, every 30 seconds or less.
- **Komodo and Kuma.** Optional. The Komodo reader adds container and stack state (exited, restarting, unhealthy). The Kuma reader shows Uptime Kuma monitors.
- **Reports.** Any machine can push a report with one `curl` call: subject, ok / warn / fail, problem, action and an optional link. Reports survive restart. A reporter that misses twice its declared interval turns yellow. The [report contract](docs/reports.md) names the fields and limits.
- **Lists.** `tasks.md`, a markdown checklist ([format](docs/lists.md)). Each `##` section is a list widget, on the right unless placed elsewhere. Open the whole file as markdown from the icon below the lists, or in any editor; start a new list with the + beside it; add, tick (with an undo), edit, delete and drag from a widget, and Tab an item under another for one level of sub-items. A page write is refused if the file changed since the page read it. Once a day, `#daily` items reset, ticked items clear, unticked items carry over. Reporters can add read-only items, shown in a different tone.
- **New services.** A pane lists inventory services not yet placed, and running Komodo stacks with no inventory entry. Place or dismiss each. Absent when nothing is waiting.
- **Pages.** Push a set of static HTML pages and Jikidō serves them under `/docs/` with their relative links intact. In edit mode, a + at the foot of the menu uploads a single HTML page under a name you give, filled with its title; an × removes it.
- **Devices.** Push a list of the devices on your network and the menu gains a devices page, one table sorted by where each is.
- **Header.** Logo, greeting by time of day, date linked to a calendar URL you set, weather from Open-Meteo, and an optional message from a list you keep, changing once a day or as often as you set, with a quiet arrow to read on to the next.

## Using it

1. Open a new tab. The cursor is in the bar.
2. Type `pap`, press Return. Paperless opens.
3. Type `!sist invoice`, press Return. SearXNG searches your files through sist2.
4. A container stops. Within a minute its name is red and the act-now pane reads *diary: not answering since 14:02 · container exited at 14:01 · open in Komodo*.
5. Restart it. On the next refresh the red and the pane are gone.

## What Jikidō is not

- Not a source of truth. It reads your inventory and never writes it. It writes only inside its own data folder.
- Not a monitoring stack. Uptime Kuma and Komodo keep their jobs.
- Not a control plane. No start, stop, restart or deploy buttons.
- Not a dashboard. No graphs, no history, no widgets that show something on a good day.
- Not for the internet. Built for a LAN and a VPN. One password guards edits.

## Naming

直堂 (*jikidō*) is the monk on duty in a Zen meditation hall, who keeps the hall in order and stays out of the way.

## Architecture

| Part | Does |
|---|---|
| Bar | Matching and fallthrough to SearXNG. Runs in the browser; never calls the server. |
| Page | Header, act-now pane, the grid of panes, edit mode. Owns `page.yaml` and `messages.txt`. |
| Lists | `tasks.md`: edits, the unseen-change rule, the daily reset. |
| Watch | Checker, Komodo reader, Kuma reader, pushed reports, staleness. One state per subject: ok, yellow, red. |
| Intake | `POST /push/<kind>/<name>` with a token. Kinds: `inventory`, `report`, `pages`. Validates each push and keeps the last good copy. |

One process in one container. Every source is read as current state on a schedule, so a restart loses nothing. Details: [docs/architecture.md](docs/architecture.md).

## Inventory

`page.yaml` stands alone: services, bookmarks and the hosts to ping can all live there. An inventory is optional, for anyone who keeps their services and machines in records of their own. Jikidō takes it in its own format, three YAML files pushed to it:

| File | Holds | Used for |
|---|---|---|
| `services.yaml` | one row per service: host, status, name, container, check and launcher flags | items, checker targets |
| `hosts.yaml` | one row per host: addresses, status, check | pings, host-down collapse |
| `devices.yaml` | everything else on the network: title, status, address, kind, where, URL | the devices page, `@` in the bar |

Each field is documented in [docs/inventory.md](docs/inventory.md), and nothing else is accepted: a push with an undocumented field or file is refused, naming it, and the last good copy stays. Whatever your records look like, a script on your side translates them into this format and pushes each file, from a git hook or by hand. `examples/` holds a sample page and inventory in this format, and the tests run on it.

## Tech stack

Python 3.12+ with uv. FastAPI serves the pages and the push API. Jinja2 renders panes on the server; HTMX refreshes each pane every 30 seconds; Alpine.js runs the typing filter. Material Design Icons, bundled. Open-Meteo for weather. Docker.

## Current state

| | |
|---|---|
| Now | Header, weather, configurable message rotation with an arrow to the next message in this browser, groups in `page.yaml` ([format](docs/page.md)), the bar and `?q=`. Password-protected editing, drag and drop, links, icons and new inventory services. Inventory, in Jikidō's own format ([format](docs/inventory.md)), and page sets pushed in and served, or single pages uploaded from the menu in edit mode; hosts can be declared in `page.yaml` alone. The checker checks services and hosts every 15 seconds, confirms failures with a second attempt, and shows grey dots or red names with act-now in a side column. Host failures collapse into one act-now line, and so do services on one host failing with the same problem. Validated reports persist across restart, detect silence, carry actions and links, and appear in maintenance and report widgets even without checker targets. Devices have a page in the menu and are found in the bar after `@`. A host's warning stays on its own line, nothing is said twice, and a yellow line can be dismissed until midnight. The lists: `tasks.md` shown as widgets, opened and saved whole from the page with no unseen change overwritten, and reset daily with catch-up after downtime ([format](docs/lists.md)). Items and sub-items added, ticked, edited, deleted, dragged and moved between levels from a widget, one line-level change each, behind the same fingerprint. Generated items: a list shows the actions of the reports `page.yaml` names for it, read only and never written into `tasks.md`. Panels: any program pushes a titled panel of lines, each with an optional link and tone, placed as a widget, with lines hidden from edit mode until they change ([format](docs/panels.md); an example plugin in `examples/plugins/`). |
| Next | The projects panel's push on the deployer's side, then v1.0 acceptance: browser use, live reboot-cycle and search witnesses, and retirement of the previous start page. |
| Later | Public release; the Komodo and Kuma readers. |

## Installation

*Not yet.* One container, one data folder mounted into it, a reverse proxy in front reachable only from your LAN or VPN, and secrets in a `.env` beside the compose file.

## Configuration

| File | Holds | Edited by |
|---|---|---|
| `page.yaml` | header settings, optional [go2rtc cameras](docs/page.md#cameras), groups and order, widget columns, icons, bookmarks, services, hosts, notes, dismissed items | edit mode or by hand |
| `tasks.md` | lists, one per `##` section | the page or by hand |
| `messages.txt` | daily messages, separated by `---` | the page or by hand |
| `icons/` | your own icons | edit mode or by hand |
| `.env` | edit password, push token, Komodo and Kuma keys | by hand only |

## Requirements

- A Docker host.
- A reverse proxy on your LAN or VPN.
- Optional: SearXNG, sist2, Komodo, Uptime Kuma, an inventory of your own, translated into Jikidō's format.

## Development

```bash
uv sync --all-groups
uv run pre-commit install
uv run pytest
uv run jikido            # serves on :8000
```

ruff, mypy strict and pytest with a 90% coverage floor run as pre-commit hooks. A sweep refuses private addresses, token-shaped strings and any name listed in a local, gitignored `.sweep-names`.

## Privacy

No telemetry, accounts or analytics. Weather uses Open-Meteo. The checker requests the service URLs you configure, including public URLs. Jikidō never writes to your inventory, Komodo or Kuma.

## Credits

The page's look follows [Flame](https://github.com/pawelmalak/flame) by Paweł Malak, which was inspired in turn by [SUI](https://github.com/jeroenpardon/sui) by Jeroen Pardon. Jikidō takes no code from either. Icons are [Material Design Icons](https://pictogrammers.com/library/mdi/); the type is Roboto. Their licenses are in `src/jikido/static/LICENSES.md`.

## License

MIT, at public release.
