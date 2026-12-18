# 直堂 Jikidō

Jikidō is a self-hosted browser start page for a homelab. Type a few letters and press
Return to open a bookmark or service. Keep checklists beside your links. When a service
stops answering, the page shows what failed, when it started and where to look.

One container runs the application. A folder on your host holds the configuration,
lists and other data. You can start with a single YAML file and add an inventory,
reports, custom panels or go2rtc cameras later.

## Installation

Use a Docker host on a trusted LAN or VPN with Git and Docker Compose installed.
**Keep the dashboard private.** The supplied Compose file publishes port 8000 on
all host interfaces. Restrict access to that port before starting the container.
Anyone who can reach the page can read lists, service details and camera settings.
The password protects editing. For access across a network, use HTTPS through a
private reverse proxy and restrict direct access to the container port.

### Start with the example

Run these commands in a new checkout. The two example files give you a grid of
links and a checklist to try.

```bash
git clone https://github.com/sageframe-no-kaji/jikido.git
cd jikido
cp .env.example .env
mkdir data
cp examples/page.yaml examples/tasks.md data/
```

Open `.env` and set `JIKIDO_EDIT_PASSWORD` to a strong, unique password to enable
the pencil. Leave `JIKIDO_PUSH_TOKEN` empty until you want another program to send
data. Keep `JIKIDO_PORT=8000` with the supplied Compose file.

The sample uses example domains and reserved addresses. Replace them in
`data/page.yaml` or expect alerts for those services. To skip checks on a service
or host, set `check: false` on its entry. Remove the latitude and longitude if you
want to skip weather requests.

```bash
docker compose up -d --build
docker compose ps
```

On the Docker host, open [Jikidō](http://localhost:8000/) and look for the **Home**
and **Elsewhere** groups and the **Today** list. The [health endpoint](http://localhost:8000/health)
returns `{"status":"ok"}`. If the page fails to load, run `docker compose logs jikido`.

### Make it yours

1. Select the pencil at the top right and sign in. Use **+** beside a group to add a
   link. Drag items and groups into place. Choose **done** to leave edit mode.
2. Start typing the link's title. The bar appears as you type. Return opens the top
   match. Exact titles come first, then prefixes, then other matches.
3. Open **Settings** in edit mode to set a greeting, logo, calendar link, time zone,
   weather location and rotating messages.
4. Use the eye on a sidebar widget to hide it. Only the crossed eye remains. Select it
   to restore the widget. Each browser remembers its choices. The **Act now** eye
   stays red and the widget reopens when the problem changes.

Back up the entire data directory and keep a separate private copy of `.env`. To
update from a clean checkout, run `git pull --ff-only` and `docker compose up -d --build`.
After editing only `.env`, run `docker compose up -d` to recreate the service with
the updated environment. Leave your existing data files in place.

## Configuration

Paths in this table are relative to the checkout with the default data mount.

| File | Purpose |
|---|---|
| [`data/page.yaml`](docs/page.md) | Header, groups, icons, bookmarks, services, hosts, widget placement, cameras and notes |
| [`data/tasks.md`](docs/lists.md) | Markdown checklists, one widget per `##` heading |
| [`data/messages.txt`](docs/page.md#the-message) | Optional replacement for the sample messages, separated by lines of `---` |
| `data/icons/` | Custom icons and logos, also available through the icon picker |
| [`.env`](.env.example) | Edit password, push token and data mount settings |

**Search.** Set `links.search` to a search URL containing `{query}`. Unmatched text
goes to that search engine. A leading `!` sends the query straight there, which works
with SearXNG bangs. A leading `@` looks for a device by title, kind or location.
You can also use Jikidō as a browser search engine through `/?q=<text>`.

**Lists.** Add, tick, undo, edit and reorder tasks from a widget. Press Tab to indent
one level. At the daily reset, checked one-offs disappear, incomplete items carry
over and `#daily` items return unchecked. The Markdown icon below the lists opens
the whole file for editing. If the file changed elsewhere, Jikidō refuses the stale write.

**Cameras.** In **Settings → Cameras**, enter the base address of your go2rtc server
and a name and stream ID for each feed. Save to add a Cameras shortcut. Tap a tile
to enlarge it and swipe to switch feeds. Your browser connects directly to go2rtc.
See [camera setup and access](docs/page.md#cameras).

## Service checks and integrations

The checker requests configured service URLs and pings hosts every 15 seconds.
It retries failures after five seconds. Watched items show a grey dot. **Act now**
shows confirmed failures in red and groups services on a failed host. Add a note
to a service to describe the next step. **Maintenance** shows yellow warnings,
which you can dismiss until midnight.

To accept pushes, set a separate `JIKIDO_PUSH_TOKEN` and recreate the container.
Trusted senders use `POST /push/<kind>/<name>` with an `Authorization: Bearer` header.
The token grants access to all push types, including HTML pages. Only accept pages
from sources you trust because their scripts run on the dashboard's origin.

| Kind | What it adds |
|---|---|
| [Inventory](docs/inventory.md) | Services, hosts or devices. Place new services in groups from edit mode. Devices appear in the menu and in `@` searches. |
| [Report](docs/reports.md) | Status, suggested actions and links from external checks. A missed reporting interval eventually raises a warning. Reports can also supply read-only list items. |
| [Panel](docs/panels.md) | A titled widget of lines and links from an external program. See the [example plugin](examples/plugins/projects.py). |
| Pages | Static page sets under `/docs/`. In edit mode, use the menu to upload or remove individual HTML pages. |

Jikidō reads inventory copies supplied to it. It never writes back to your source
inventory. The app has no telemetry. Weather requests send configured coordinates
to Open-Meteo. The checker contacts the addresses you configure.

## Development

Python 3.12 and uv run the service locally. FastAPI serves Jinja2 templates, HTMX
refreshes page regions, and Alpine.js filters links in the browser. See the
[architecture](docs/architecture.md) and [sample data](examples/).

```bash
uv sync --all-groups
uv run pre-commit install
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests scripts
uv run pytest
JIKIDO_HOST=127.0.0.1 uv run jikido
```

For a local run outside Compose, set environment variables in the shell. The app
reads `JIKIDO_DATA_DIR` (default `data`), `JIKIDO_HOST`, `JIKIDO_PORT` and the two
access variables directly. Use a separate data folder if another instance is running.

The test suite enforces a 90% coverage floor. The pre-commit sweep checks for
private addresses, token-shaped strings and any names you list in a local,
Git-ignored `.sweep-names` file.

## Credits and license

直堂 (*jikidō*) is the monk on duty in a Zen meditation hall, who keeps the hall
in order and stays out of the way.

The page's look follows [Flame](https://github.com/pawelmalak/flame) by Paweł Malak,
which was inspired by [SUI](https://github.com/jeroenpardon/sui) by Jeroen Pardon.
Jikidō takes no code from either. The icons are [Material Design Icons](https://pictogrammers.com/library/mdi/)
and the type is Roboto.

Jikidō is available under the [MIT license](LICENSE). See the
[third-party notices](src/jikido/static/LICENSES.md) for bundled assets.
