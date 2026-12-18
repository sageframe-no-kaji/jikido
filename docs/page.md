# `page.yaml`

How the page looks. It lives in the data folder and is edited two ways: by hand, and from the
page in edit mode (the pencil at the top right, behind `JIKIDO_EDIT_PASSWORD`). Edit mode drags
groups and items; adds, renames and removes groups; adds any service or bookmark to a group with
the group's **+**, or makes a new link there; changes an item's title (and a link's URL) with its
pencil, or deletes a link; and, under **settings**, changes the header, its logo and
`messages.txt`. The logo is chosen from the icons in `icons/`, or uploaded there, and **none**
removes it. Each
page edit rewrites the file and keeps every comment written by hand. If the file changed by hand
since the page read it, the edit is refused and the page reloads. Jikidō reads the file on every refresh, so a saved change shows
within 30 seconds. A mistake does not
take the page down: Jikidō keeps showing the last good version and prints one line at the
bottom of the page naming the problem. Unknown fields are refused, so a typo is reported.

```yaml
header:
  name: Ada                     # the greeting: "Good morning, Ada"
  logo: logo.svg                # a file in the data folder's icons/
  calendar: https://calendar.example.com/   # where the date links
  timezone: Europe/London       # IANA name; greeting, clock and message. Default UTC
  latitude: 51.50               # weather; no location, no weather
  longitude: -0.12
  units: metric                 # or imperial
  messages: true                # a message from messages.txt
  message_every: 1440           # minutes until the next one; the default is once a day

links:
  domain: example.net
  pattern: "https://{name}.{domain}"     # where an inventory service opens (the default)
  search: "https://search.example.net/search?q={query}"   # where the bar sends no match

columns:                        # the grid: a list of columns, each a list of panes
- - group: Work
    items: [paperless, notes, vine]
- - group: Elsewhere
    items: [printer]

widgets:                        # the columns beside the grid, top to bottom
  left: [act-now, maintenance, reports]  # the defaults: every status widget on the left
  right: []                     # reports may be report:<reporter> for an individual report
                                # every list in tasks.md goes on the right unless placed here,
                                # then every pushed panel: panel:<panel>

lists:                          # the lists in tasks.md (lists.md)
  reset: "04:00"                # when the daily reset runs, on the header's clock (the default)
  reporters:                    # generated items: which reports add read-only items to a list
    sageframe-next: [state-memory]

bookmarks:                      # anything that is not a service
  vine: {title: Amazon Vine, url: https://www.example.com/vine}

services:                       # services defined here, for anyone with no inventory to push
  printer: {title: Printer, url: http://printer.example.net, host: shelf}   # check: false to leave it unwatched

hosts:                          # machines to ping, for anyone with no inventory to push
  shelf: {addresses: [192.0.2.30]}         # check: false for one that sleeps

titles:                         # display names, mostly for inventory services
  paperless: Paperless

icons:                          # an MDI name, or a file in the data folder's icons/
  paperless: paperless.svg
  vine: sprout

notes:                          # what act-now says to do when the item is red
  paperless: restart the stack in Komodo

dismissed: [old-wiki]           # inventory services kept out of edit mode's New pane
```

## Fields

Every field the file takes. Anything else is refused.

| Section | Field | Meaning |
|---|---|---|
| `header` | `name` | the greeting's name |
| | `logo` | a file in `icons/`; set or removed under **settings** too |
| | `calendar` | where the date links |
| | `timezone` | an IANA zone name; default `UTC` |
| | `latitude`, `longitude` | where the weather is; both, or no weather |
| | `units` | `metric` (default) or `imperial` |
| | `messages` | `true` (default) to show a message from `messages.txt` |
| | `message_every` | minutes until the next message; default 1440 |
| `cameras` | `relay` | HTTP or HTTPS base address of go2rtc, including any path prefix |
| | `feeds` | one or more cameras in display order, each with a display `name` and a unique `stream` ID |
| `links` | `domain` | fills `{domain}` in `pattern` |
| | `pattern` | where an inventory service opens; must contain `{name}` |
| | `search` | where the bar sends text that matches nothing; must contain `{query}` |
| `columns` | `group` | a pane's title |
| | `items` | the keys it holds, in order |
| `widgets` | `left`, `right` | widget names, top to bottom |
| `lists` | `reset` | when the [lists](lists.md)' daily reset runs, as `HH:MM` in `timezone`; default `04:00` |
| | `reporters` | a list's key → the reporters whose reports add [generated items](lists.md#generated-items) to it, in order |
| `bookmarks` | `title`, `url` | a link that is not a service |
| `services` | `title`, `url` | a service defined here |
| | `host` | the host it runs on; when that host is down it turns red with it |
| | `check` | `false` to leave it unwatched; default `true` |
| `hosts` | `addresses` | the addresses to ping, at least one |
| | `check` | `false` to leave it unpinged; default `true` |
| `titles` | | key → display name |
| `icons` | | key → MDI name or file in `icons/` |
| `notes` | | key → what act-now says to do when it is red |
| `dismissed` | | inventory keys kept out of the New pane |

Edit mode never writes `hosts:`, `widgets:` or `lists:`; edit them by hand. Every page edit keeps them as
written.

## Cameras

Open **Settings → Cameras**, enter the go2rtc address, then choose **Add camera** for
each feed. Enter the name to show and the stream ID configured in go2rtc. Save to
show Cameras in the menu, in the search bar and above the first group's links.
Remove every camera and save to turn it off. A hand-written section looks like this

```yaml
cameras:
  relay: https://relay.example.org
  feeds:
    - {name: Garden, stream: garden}
    - {name: Gate, stream: gate-2}
```

Use stream IDs made of letters, digits, spaces, dots, dashes and underscores.
Keep credentials and source URLs out of these settings. Anyone who can read the
dashboard can open `/cameras` and see the relay address and stream IDs. Each browser
connects directly to go2rtc, so it needs access to that server and permission to
request media from the dashboard's origin. Use an HTTPS relay for an HTTPS dashboard.

Select a feed to enlarge it. Swipe or use the arrows to switch cameras. The player
labels refreshed snapshots when live playback fails. **Direct feed** opens the
go2rtc player. Jikidō stores the configuration only.

## The message

With `messages` on, the header shows one entry from `messages.txt`. The entries take turns in
file order, one per slot of `message_every` minutes counted on the page's clock, and every
browser shows the same one.

A faint → after the message shows the next entry, wrapping round at the end. It shows when the
message is hovered or the arrow has focus, and always on a touch screen. It changes only what
this browser shows, needs no password and writes nothing. The browser keeps its steps, with the
slot they were taken in, in its local storage, and sends them as `/partials/header?skip=n&slot=s`
with every refresh; `/` takes the same two. The server counts `skip` only in the slot it names,
so when the slot changes every browser is back on the scheduled entry. A `skip` that is not a
whole number counts as 0. Without local storage, as in a private window, the steps last until a
reload. There is no arrow when there is only one entry.

## Items

A group names its items by key: an inventory service's key ([inventory](inventory.md)), or a
key under `bookmarks` or `services` here. If a key is used twice, the entry in `page.yaml` wins. A key
that names nothing shows as plain text in its place, with a notice. A link made on the page gets
its title as its key, in lower case with words joined by `-`.

An inventory service opens at `pattern` when it has `launcher: true`, `status: active` and a
`name`. A service with no `name` has no address by name; it can sit in a group as plain text but
the bar cannot open it. Give it a bookmark if it has a page worth opening.

An item's title is `titles[key]`, else its own `title`, else the service's `name`, else its key.
The bar matches on the title: exact, then prefix, then substring, ignoring case; ties are
alphabetical.

An icon is a [Material Design Icons](https://pictogrammers.com/library/mdi/) name without the
`mdi-` prefix, or the name of an SVG, PNG, JPEG, WebP or ICO file in `icons/`. An item with no
`icons:` entry shows the icon named like it: a file in `icons/` whose name is the item's key, its
title, or its key after the host prefix (`attic-paperless` → `paperless.svg`), else the MDI icon
of that name, else a plain bookmark. In edit mode, an item's pencil searches both sets and
uploads new icons into `icons/` (up to 512 KB; an existing name is not replaced).

## The light

Jikidō checks every 15 seconds, all at once, the way you reach each thing:

- every service with `check: true` (the default) that has an address: an inventory service at
  its `pattern` address, a page service at its `url`. Any answer below 500 is up, a login page
  or a redirect included. A 5xx, a refused connection, a certificate error or no answer in
  4 seconds is down.
- every host under `hosts:` here, and every host in the [inventory](inventory.md) whose
  `status` is unset or `active`, pinged at each of its `addresses`. Any address answering is up.
  A host with `check: false`, such as a laptop that sleeps, is not pinged. A host named both here
  and in the inventory takes the entry here, with a notice.

A failure is tried again 5 seconds later; only a second failure counts. Every watched item
carries a small grey dot. When it is down the dot and the name turn red, in place, and the
*act-now* box says what is wrong, since when, and where to look: the item's
`notes:` entry if it has one (set it in edit mode with the item's pencil), else its host and
container. When a host is down, everything on it turns red and act-now shows one line for the
host. When a host is up and two or more of its services fail with the same problem, act-now
shows one line for them, naming the host, the count, the problem and each service; a note is
not shown there, only when the service fails alone. An item nothing watches, such as a bookmark, has no dot. Nothing is ever green.

The page cannot report the machine it runs on or the proxy in front of it: if either is down,
the page does not load.

## Widgets

A column either side of the grid holds widgets, boxes that are not links, their tops level with
the first group. `widgets:` names which go left and which go right, top to bottom; the grid in
the centre keeps its width. A window too narrow for three columns puts the left's widgets
between the header and the grid and the right's below the grid.

Tap the eye beside a widget's title to hide the entire widget. Only the crossed eye
remains. Hover over it to see the widget's name or tap it to bring the widget back.
Each browser remembers these choices separately. The Act now eye stays red, and the
widget reopens when the problems change.

| Widget | Shows | Quiet when |
|---|---|---|
| `act-now` | every red item and host: what is wrong, since when, where to look | nothing is red |
| `maintenance` | yellow subjects and reporters that have gone silent | nothing is yellow |
| `reports` | one widget per report, with what it says that act-now and Maintenance do not already show | it has nothing else to say |
| `report:<reporter>` | just the named reporter, the same way | that report has nothing else to say |
| `list:<list>` | one list from [`tasks.md`](lists.md): its heading, unticked items and [generated items](lists.md#generated-items) | never; an empty list shows its heading |
| `panel:<panel>` | one [pushed panel](panels.md): its title and lines | it has no line to show, or has never been pushed |

Act-now cannot be hidden: when neither side names it, it heads the left. A widget named twice is
refused. Maintenance defaults to the left unless placed elsewhere. When no report widget is
named, `reports` defaults to the left, below Maintenance. Naming `report:<reporter>` replaces that automatic
set with your selection; unselected failures still appear in act-now or maintenance.
Choose `reports` or individual `report:<reporter>` widgets; combining them is refused
so a report is not shown twice.

A list's key is its heading in lower case with its words joined by `-`: `## Sageframe next` is
`list:sageframe-next`. Every list not named goes on the right, below what is placed there, in
the order of `tasks.md`. A list named here that the file does not have shows nothing. Every
pushed panel not named follows the lists on the right, in order of name.

[Pushed reports](reports.md) also colour service and host names when the checker is off.
A host warning is the host's own Maintenance line and leaves its services' dots grey; a host
failure turns them red and collapses their act-now lines. Arbitrary report subjects remain visible without launcher entries.
Reporter actions and links take precedence over an item's note at the winning severity.

### Dismissing yellow

Each yellow line has an ×. It hides that line, and the yellow on the item it names, until midnight
in the page's time zone. A dismissal is for one subject and one problem, so a different problem
on the same subject shows at once. Red lines have no ×: act-now cannot be hidden. No password is
needed. Dismissals are kept in `dismissed-yellow.json` in the data folder and survive a restart.

## New services

In edit mode, a *New* pane above the grid lists every inventory service that can be opened,
that no group holds and that is not under `dismissed:`. Each can be placed into a group or
dismissed. Outside edit mode the pencil shows how many there are. A dismissed service stays in
the bar and in every group's **+**.

The page writes lists in this style: `columns:` with each column at the margin, and each group's
items on one line. A file written in another valid style is rewritten in this one on the first
page edit, comments kept.

A URL written without a scheme (`example.com/x`) gets `https://`. `javascript:` and `data:` URLs
are refused.
