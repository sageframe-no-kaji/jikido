# 直堂 Jikidō

Jikidō is a self-hosted browser start page for a homelab. Type a few letters and press
Return to open a bookmark or service. Keep checklists beside your links. When a service
stops answering, the page shows what failed, when it started and where to look.

Jikidō grew out of using [Flame](https://github.com/pawelmalak/flame) by Paweł Malak.
The layout and the pleasure of opening a favorite link with a few keystrokes owe
a great deal to Flame. Jikidō’s code was written independently.

You open the browser to check your mail and see a red light beside **Photos**.
The photo server is up, but the overnight backup failed. **Act now** tells you
the drive went offline. When the backup job reports success, the alert disappears.

![Jikidō showing partly cloudy weather at 56°F, a red Photos backup failure, a yellow Nextcloud storage warning, grey lights for Home Assistant and Jellyfin, and two checklists beside the links](docs/dashboard.png)

*The [starter files](examples/start/) include bookmarks and checklists. This
example adds weather, monitored services and a Projects panel using sample data.*

One Docker container serves the page. Your links, lists, icons and settings live in
a folder on the host. Start with bookmarks alone, add checks for your own services,
or connect tools you already use through [plugins](#plugins-and-integrations).

## Install with Docker

You need Docker with Compose, a shell and `curl`. The
[public image](https://github.com/users/sageframe-no-kaji/packages/container/package/jikido)
is available for Linux AMD64 and ARM64. The starter uses
`ghcr.io/sageframe-no-kaji/jikido:latest`. Jikidō is in active development.

**Keep the dashboard private.** Anyone who can reach it can read lists, service
details and camera settings. The password protects editing. The starter binds to
this computer only. For access from a phone or another computer, use an HTTPS
reverse proxy on the host and restrict access to your trusted LAN or VPN.

### 1. Get the starter files

Start in a new, empty directory. These commands download the
[Compose file](examples/start/compose.yaml), a [page of bookmarks](examples/start/page.yaml)
and [two checklists](examples/start/tasks.md). You can skip Git and Python.

```bash
base=https://raw.githubusercontent.com/sageframe-no-kaji/jikido/main/examples/start
mkdir data
curl -fsSL "$base/compose.yaml" -o compose.yaml
curl -fsSL "$base/page.yaml" -o data/page.yaml
curl -fsSL "$base/tasks.md" -o data/tasks.md
(umask 077 && printf 'JIKIDO_EDIT_PASSWORD=\nJIKIDO_PUSH_TOKEN=\n' > .env)
```

Open `.env` in a text editor. Put a strong, unique password after
`JIKIDO_EDIT_PASSWORD=` and save the file. For a password containing special
characters such as `$`, use single quotes around the value. A blank password
disables editing. Leave `JIKIDO_PUSH_TOKEN` empty until you connect a sender.

### 2. Start Jikidō

Run these commands in the same directory.

```bash
docker compose pull
docker compose up -d
docker compose ps
```

Open [Jikidō](http://127.0.0.1:8000/) on the Docker host. Look for a greeting
addressed to Ada, the **Daily** group and the **Today** list. On smaller
screens the lists follow the links. The starter links under **Homelab** open the
projects’ websites. No checks run until you add services or hosts.

### 3. Make it yours

1. Type `wik`. The search bar appears and **Wikipedia** comes first. Press Return
   to open it, then use your browser’s Back button to return.
2. Select the pencil at the top right, enter your password and press Return.
   Select **+** beside **Daily**. Under **New link**, enter `Weather` and
   `https://www.weather.gov/`, then select **add**. Drag the link into position.
3. Open **settings** to replace Ada’s name and enter a time zone such as
   `America/New_York`. You can also set a logo, calendar link, weather location
   and rotating messages.
   Save, then select **done** to leave edit mode. Type `wea` to find Weather.
4. Tick **Charge both batteries** under **Today**. The task disappears from the
   page. You have eight seconds to undo it. Select the Markdown icon below
   the lists to see the checked line in the file.

To use Jikidō every day, set your browser’s home or startup page to the address
you just opened.

## How the dashboard works

**Search.** Matching happens in your browser. Exact titles come first, then
prefixes, then matches anywhere in the title. Set `links.search` in
`data/page.yaml` to a search URL containing `{query}` to send unmatched text to
your search engine. A leading `!` sends the query straight there, which works
with SearXNG bangs. Use `@` to find an inventory device by title, kind or
location. The browser address bar can also send searches to `/?q=<text>`.

**Lists.** Each `##` heading in `data/tasks.md` creates a widget. Add, edit or
reorder tasks on the page. Press Tab to indent one level. At 04:00 in the page’s
time zone by default, completed one-offs disappear from the file, unfinished tasks
carry over and items marked `#daily` return unchecked. If the file changes while
you edit it, Jikidō refuses the stale write. See the [list format](docs/lists.md).

**Widgets.** Select the eye beside a heading to hide that widget. Only the crossed
eye remains. Select it to bring the widget back. Each browser remembers its own
choices. The **Act now** eye stays red and the widget reopens when the problems change.

**Weather.** Open **settings**, enter latitude and longitude, choose metric or
imperial units and save. The header shows current conditions, the temperature
and today’s high and low. Jikidō sends the coordinates to Open-Meteo every
30 minutes and keeps the last reading if a request fails. Leave both fields
blank to turn weather off.

**Cameras.** If you already run go2rtc, open **settings → Cameras**, enter its
base address and add each camera’s name and stream ID. Save to add the Cameras
shortcut. Select a tile to enlarge it, then swipe or use the arrows to switch
feeds. The browser connects directly to go2rtc. Jikidō stores the settings and
never records video. See [camera access and playback](docs/page.md#cameras).

### Read the service lights

| Light beside a link | What it means |
|---|---|
| Grey | Jikidō watches the service and has no current warning or failure to show. |
| Yellow | A warning appears in **Maintenance**, such as Nextcloud running low on space. |
| Red | A check failed twice or a sender reported a failure. **Act now** shows the problem and any suggested action. |
| No light | Jikidō has no status to display for this link. Ordinary bookmarks have no light. |

### Watch a service

A bookmark opens a URL. For a service, Jikidō also checks whether the URL responds.
For example, to watch a photo server, add this top-level section to the starter
`data/page.yaml`, replacing the example URL with one the container can reach.

```yaml
services:
  photos:
    title: Photos
    url: https://photos.example.net/
notes:
  photos: Check the photo server and its storage mount.
```

Under `columns`, change the **Homelab** group’s existing `items` line to
`items: [photos, assistant, immich, jellyfin, nextcloud]`. Save and reload.
Look for the light beside **Photos**. Set `check: false` on a service or host
to skip checks.

Jikidō requests service URLs and pings configured hosts every 15 seconds. It
retries failures after five seconds. **Act now** shows confirmed failures in red,
including your note. If a host goes down, its services turn red together and the
widget shows a single host problem. **Maintenance** shows yellow warnings you can
dismiss until midnight.

A working photo server can still miss a backup. To catch that, have the backup
job send a report with its result.

## Plugins and integrations

A plugin is a program you run separately. It sends data to Jikidō over HTTP.
Use a **report** when the page should flag a problem and a **panel** when you
want to display a few lines of text and links. Each push replaces that sender’s
previous data of the same kind. If validation fails, the last good copy remains.

| Send | What appears on the page |
|---|---|
| [Report](docs/reports.md) | A failed backup in **Act now**, a warning in **Maintenance**, or read-only tasks in a list. A missed reporting schedule also triggers a warning. |
| [Panel](docs/panels.md) | A widget like **Projects** in the screenshot. Tap a long line to expand it. In edit mode, hide a line until its content changes. |
| [Inventory](docs/inventory.md) | Services to place in groups, hosts to check and devices to find with `@`. Jikidō never writes back to your inventory. |
| Pages | Static HTML page sets under `/docs/`. You can also upload or remove individual HTML pages from the menu in edit mode. |

The current build uses one shared push token. Plugin-specific settings, separate
tokens and a calendar events widget are still proposals. The calendar setting
already available links the date in the header to a URL.

### Try the Projects plugin

The [example Python program](examples/plugins/projects.py) turns a
[sample status file](examples/plugins/status.json) into a Projects panel.
With Python 3.12 on the host, preview the JSON without sending anything.

```bash
plugins=https://raw.githubusercontent.com/sageframe-no-kaji/jikido/main/examples/plugins
curl -fsSL "$plugins/projects.py" -o projects.py
curl -fsSL "$plugins/status.json" -o status.json
python3 projects.py status.json --dry-run
```

To send it, set `JIKIDO_PUSH_TOKEN` in `.env` to a new random secret distinct
from the edit password. Run `docker compose up -d` to apply it. **Only give this
token to trusted senders.** It authorizes all four push types, including HTML
whose scripts run on the dashboard’s origin.

The example replaces any existing panel named `projects`. On a fresh install,
run this in Bash from the same directory and paste the token when prompted.

```bash
(
  export JIKIDO_URL=http://127.0.0.1:8000
  read -rsp 'Push token: ' JIKIDO_PUSH_TOKEN
  echo
  export JIKIDO_PUSH_TOKEN
  python3 projects.py status.json
)
```

Reload the dashboard and look for **Projects**. The example runs once and declares
an hourly schedule. Run it hourly to keep the panel current. After more than two
hours without a push, Jikidō warns you. If you’re just trying it out,
[clear the demo panel and its schedule](docs/panels.md#clear-the-demo-panel)
when you finish.

To build your own sender, use
`POST /push/<kind>/<name>` with an `Authorization: Bearer` header and the format
linked in the table.

## Configuration and updates

Back up the entire `data/` directory and keep a separate private copy of `.env`.
The container mounts `data/` at `/data`. Keep that directory in place when updating.

| File | Purpose |
|---|---|
| [`data/page.yaml`](docs/page.md) | Header, groups, icons, bookmarks, services, hosts, widget placement, cameras and notes |
| [`data/tasks.md`](docs/lists.md) | Markdown checklists |
| [`data/messages.txt`](docs/page.md#the-message) | Optional replacement for the bundled messages, separated by lines of `---` |
| `data/icons/` | Custom icons and logos, also available through the icon picker |
| [`.env`](.env.example) | Edit password and push token. The source checkout also supports a host data path override. |

Jikidō has no telemetry. The checker contacts the addresses you configure.

To update the published image, run `docker compose pull` followed by
`docker compose up -d` in the install directory. For changes to `.env` alone,
run just `docker compose up -d`. Repeating the starter downloads would overwrite
your settings and lists.

### Troubleshooting

| Symptom | What to check |
|---|---|
| The page won’t open | Run `docker compose ps` and `docker compose logs jikido`. On the Docker host, [health](http://127.0.0.1:8000/health) should return `{"status":"ok"}`. |
| Port 8000 is in use | In the starter Compose file, change the mapping to `127.0.0.1:8080:8000`, run `docker compose up -d` and use port 8080 in the browser and plugin URL. |
| The pencil is missing | Check that `JIKIDO_EDIT_PASSWORD` has a value in `.env`, then run `docker compose up -d`. |
| A service stays red | Check that the container can reach the configured URL. Inside the container, `localhost` refers to the container itself. |
| A camera won’t play | Open **Direct feed** on the same device. Check access to the relay, its stream ID and the HTTPS settings in the [camera guide](docs/page.md#cameras). |

### Build from source instead

With Git and Docker Compose installed, use a new checkout. The repository’s
[Compose file](compose.yaml) builds locally and publishes port 8000 on all host
interfaces by default. Restrict access before starting it. Keep `JIKIDO_PORT=8000`
and set your edit password in `.env` as above.

```bash
git clone https://github.com/sageframe-no-kaji/jikido.git
cd jikido
cp .env.example .env
mkdir data
cp examples/start/page.yaml examples/start/tasks.md data/
```

After editing `.env`, run `docker compose up -d --build`. To update a clean checkout,
run `git pull --ff-only` and `docker compose up -d --build`. The separate
[monitoring example](examples/page.yaml) uses reserved addresses and example domains.
Expect alerts until you replace them or disable their checks. Remove the coordinates
to skip weather requests.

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

Flame’s design was inspired by [SUI](https://github.com/jeroenpardon/sui) by
Jeroen Pardon. Jikidō uses [Material Design Icons](https://pictogrammers.com/library/mdi/)
and Roboto.

Jikidō is available under the [MIT license](LICENSE). See the
[third-party notices](src/jikido/static/LICENSES.md) for bundled assets.
