# Pushed panels

A panel is a box of lines to read, sent by a plugin: any program, on any machine, that posts JSON
to `POST /push/panel/<name>` with `Authorization: Bearer <JIKIDO_PUSH_TOKEN>`. Nothing from the
plugin runs inside Jikidō. A push replaces that panel's whole previous content. Jikidō validates
the complete body before replacing the saved file, so a refused push leaves the previous panel in
use.

A panel says something to read; a [report](reports.md) says how something is. A panel line never
colours an item and never enters act-now or Maintenance. Send conditions as reports.

```json
{
  "panel": "projects",
  "title": "Projects",
  "link": "https://projects.example.com/",
  "expected_every": 3600,
  "lines": [
    {
      "key": "garden",
      "label": "Garden",
      "text": "Plan the spring beds, then order the seed",
      "note": "dev",
      "link": "https://projects.example.com/garden",
      "tone": "plain"
    },
    {
      "key": "shed",
      "label": "Shed",
      "text": "no next step set",
      "tone": "quiet"
    }
  ]
}
```

Send that document as `panel.json`:

```sh
curl --fail-with-body --max-time 10 \
  -H "Authorization: Bearer $JIKIDO_PUSH_TOKEN" \
  -H 'Content-Type: application/json' \
  --data-binary @panel.json https://start.example.com/push/panel/projects
```

| Field | Rule |
|---|---|
| `panel` | Matches the URL name; 1–64 lowercase letters, digits, hyphens or underscores; begins with a letter or digit |
| `title` | The panel's heading, 1–200 characters |
| `link` | Optional absolute HTTP or HTTPS URL, up to 2,048 characters; the heading opens it |
| `expected_every` | Optional integer seconds, from 1 to 2,678,400 (31 days); without it the panel never goes silent |
| `lines` | Up to 500 lines, in the order shown; an empty list is valid and clears the panel |
| `key` | What the line is about, unique in the panel: 1–128 letters, digits, `.`, `_`, `-` or `:`, beginning with a letter or digit |
| `label` | Optional, up to 200 characters, shown first and in bold |
| `text` | Required, nonblank, up to 2,000 characters |
| `note` | Optional, up to 200 characters, shown small after the text |
| `link` (line) | Optional absolute HTTP or HTTPS URL; the label opens it, or an arrow after the text when there is no label |
| `tone` | `plain` (the default), `quiet` or `strong` |

Unknown fields and repeated keys are refused. Every run of whitespace in `title`, `label`, `text`
and `note`, newlines included, is kept as one space; the text is plain and shown as written,
escaped. The body limit is 1 MiB. A successful push returns the stored filename, the line count
and the server's receipt time. Missing or wrong tokens return 401; pushes with no configured
token return 503; empty bodies return 400; over-limit bodies 413; invalid documents 422, with the
field or problem named.

Jikidō stores one `panels/<name>.json` in its data folder, holding the validated panel and the
time it was `received`.

## On the page

A panel is a widget. `panel:<name>` in `widgets:` in [page.yaml](page.md#widgets) places it; a
panel not placed there goes on the right, below the lists, in order of name. A panel placed
there that has never been pushed shows nothing.

- Each line shows its label, its text and its note, clamped to two lines. A tap or click on the
  line opens the whole of it, and a second closes it. An open line stays open when the page
  refreshes.
- `plain` is the page's ink. `quiet` is the grey of headings, for a line that matters less, such
  as one with nothing set or one that is out of date. `strong` sets the text in a heavier weight,
  for a line to read first. A tone changes only its own line: there is no yellow or red tone.
- A panel with no lines to show is absent.
- A panel with `expected_every` that has not been pushed for twice that long gets a yellow line
  in Maintenance, titled with the panel's name, and keeps showing its last lines. It can be
  dismissed until midnight like any yellow line. A fresh push clears it.

## Hiding a line

A plugin sends every line; which to see is the page's choice. Signed in, in edit mode (the
pencil), each line has a hide button. A hidden line leaves the panel, and **hidden (n)** at the
panel's foot lists it with a show button that brings it back.

A hide holds for the line exactly as it was sent. When the plugin sends anything different for
that key, a new text, note, label, link or tone, the line shows again. A line that leaves the
panel and comes back unchanged stays hidden. Signed out there is no hide button and the hidden
lines are not listed.

The hidden lines live in `panels-hidden.json` in the data folder, by panel and key, at most 1,000
per panel. A file that cannot be read counts as nothing hidden, with a notice under the grid.
Hiding needs the edit session; Jikidō refuses a hide for a line that has changed since the page
showed it, and redraws the panel.

## What a producer sends

A plugin decides what each line says. Jikidō shows what it is sent, so these rules are the
producer's:

- **Plain text.** Remove markdown marks (`**`, `__`, backticks, a leading `- ` or `#`); send words.
- **Cut, do not overflow.** Send at most 2,000 characters of `text`. Cut longer text at the last
  word before the limit and end it with `…`.
- **Put the point first.** The page clamps a line to two lines, so the start of the text is what
  is read. For a project, that is its next step in one sentence, as `Next: …`.
- **Then say what happened last,** in one sentence, as `Last: …`, when the source records it.
- **Lead with a hold only when there is one.** When a thing cannot move until something else
  happens, start its line with `Blocked: …` and send it in the `strong` tone. Open to-dos are not
  holds. Leave them to the page the line links to; on the line they push the next step out of
  view.
- **Say when there is nothing to say.** A thing with nothing set sends `no next step set` in the
  `quiet` tone rather than an empty line.
- **Say when it is old.** A line whose source is out of date keeps its text, takes the `quiet`
  tone, and says how old in its `note`, such as `as of 12 Oct`. A blocked line keeps `strong`.
- **One line per thing,** keyed by something that does not change, such as a project's id, so a
  hide stays with it.
- **Send the lines in reading order.** The panel shows them in the order sent. For projects, the
  most recently active comes first.
- **Send everything every time.** A key left out is gone from the panel.
- **Declare `expected_every`** if a quiet plugin is a thing to fix; leave it out for a plugin
  that pushes only when something changes.

## Writing a plugin

`examples/plugins/projects.py` is a whole plugin in one file, with the standard library only. It
reads a status file of projects (`examples/plugins/status.json`), follows the rules above, and
prints the panel, or posts it:

```sh
python3 examples/plugins/projects.py examples/plugins/status.json --dry-run
JIKIDO_URL=https://start.example.com JIKIDO_PUSH_TOKEN=... \
  python3 examples/plugins/projects.py examples/plugins/status.json
```

Run it from a scheduler on whichever machine holds the data, or straight after the data changes.
`examples/panels/projects.json` is the document it sends.

## Clear the demo panel

If you tried the [Projects example](../README.md#try-the-projects-plugin),
stop any scheduled runs first. The following Bash command replaces the entire
`projects` panel on the local starter installation. Use it only for the demo.

```bash
(
  read -rsp 'Push token: ' token
  echo
  printf 'Authorization: Bearer %s\n' "$token" |
    curl -fsS -H @- -H 'Content-Type: application/json' \
      --data '{"panel":"projects","title":"Projects","lines":[]}' \
      http://127.0.0.1:8000/push/panel/projects
)
```

The response should include `"lines":0`. Reload the page. The empty list removes
the widget, and omitting `expected_every` stops future warnings about missed pushes.
