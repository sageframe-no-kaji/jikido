# The lists: `tasks.md`

The lists are one markdown file, `tasks.md`, in the data folder beside `page.yaml`. Each `##`
section is one list, shown on the page as a widget. The file is plain GitHub checklist markdown,
so any editor can open it in place, and the page can open it too: the markdown icon below the
lists.

```markdown
## Today
- [ ] stretch #daily
- [ ] call the plumber
  ask about the boiler too
  - [ ] find the boiler's model number

## Sageframe next
- [ ] write the jikido README
```

## The format

- Each `##` heading starts a list, named by its heading text.
- An item is a `- [ ] text` or `- [x] text` line at the start of a line, inside a list. `[X]`
  counts as ticked too.
- An item whose last word is `#daily` repeats daily. The page shows a ↻ after it in place of
  the `#daily`.
- An indented line directly below an item belongs to that item. It is kept with the item.
- **Sub-items.** Among those lines, an indented `- [ ]` or `- [x]` line (spaces or a tab) is a
  sub-item of the item. Any other indented line is a note: kept, not shown. There are two levels
  only. A line indented deeper than a sub-item is a note of that sub-item, a checklist line
  included. A note no deeper than the sub-items belongs to the item and ends the sub-item above
  it. A tab counts as four spaces. `#daily` works on a sub-item as on an item.
- Everything else stays exactly as written and is never shown: prose, other bullets, `###`
  headings, blank lines, frontmatter, anything before the first `##`. A checklist line before
  the first `##` belongs to no list.

Jikidō keeps every line. A file read and written back unchanged is the same bytes, and every
write changes only the lines it means to change.

## On the page

Each list is a widget, on the right by default, in the order of the file. The widget shows the
list's heading and its unticked items in file order, each with its unticked sub-items indented
under it. Ticked items stay in the file until the reset, but the page does not show them, so a
box ticked in an editor is gone from the page within 30 seconds. Ticking an item hides its
sub-items with it. A list with nothing unticked shows its heading only.

`widgets:` in `page.yaml` places a list anywhere, as `list:<key>`: the heading in lower case with
its words joined by `-`, so `## Sageframe next` is `list:sageframe-next`. A second list with the
same heading takes `-2`. See [`page.yaml`](page.md#widgets).

## Changing items on the page

Signed in with the pencil, every list widget can change its items one at a time, with no edit
mode. On a phone, a tap does what a click does. Signed out, the widgets only read, and the item
routes answer 401 (403 when `JIKIDO_EDIT_PASSWORD` is not set). A square, clicked or tapped while
signed out, asks for the password as the pencil does; signing in there makes the lists editable
and does not open edit mode.

- **Tick.** The box before an item ticks it in `tasks.md` and the item leaves the widget. For
  8 seconds, "ticked · undo" stays in its place; undo unticks it.
- **Edit.** Click an item's text to turn it into a field holding the item as written, `#daily`
  included. Enter saves what you typed, Esc or a click elsewhere cancels. The × in the field
  deletes the item, with its notes and sub-items. The field's ⇥ and ⇤ change its level, as Tab
  and Shift-Tab do below, so a phone can do it too.
- **Add.** The field at the foot of a widget adds an unticked item after the list's last item
  and its lines. Type `#daily` at the end to make it daily. Tab in the field moves it under the
  last item showing, and what you add there is a sub-item of that item; so does the ⇥ beside the
  field, which then reads ⇤. The field stays there for the next one, until Shift-Tab or the ⇤
  brings it back to the top level.
- **Reorder.** Drag an item; on a touch screen, press and hold it first, so a swipe still
  scrolls the page. An item moves with its sub-items and notes; a sub-item moves among
  its item's sub-items. Nothing moves between lists or between levels by dragging.
- **Change level.** In the edit field, Tab or ⇥ makes the item a sub-item of the nearest item showing
  above it, at the end of that item's sub-items; ticked items in between stay where they are. An
  item that has sub-items cannot itself become one. Shift-Tab or ⇤ makes a sub-item an item again,
  placed after its old item and that item's sub-items. A new sub-item takes the indentation of
  the sub-items already there, or two spaces. Its notes move in or out with it.

Each change rewrites only the lines of the item it acts on. Every other line in the file stays
exactly as it was.

Each change carries the fingerprint of the file the widget last read, as Save does below. If
`tasks.md` has changed since, by hand or from another tab, the change is refused and nothing is
written. The widget reloads with the file as it is now and a notice, and you repeat the change.
The side columns refresh every 30 seconds, but not while a list field is in use or an undo is
showing.

## Generated items

A [pushed report](reports.md) can add items to a list that no one writes into `tasks.md`.
`lists: reporters:` in [`page.yaml`](page.md#fields) names, for a list's key, the reporters
whose reports feed it:

```yaml
lists:
  reporters:
    sageframe-next: [state-memory]
```

From each named reporter's last good report, every `ok` entry with an `action` is one item; its
text is the action as sent. Items follow the report's order, and several reporters the order
named. Entries that are `warn` or `fail` are not items: they stay in act-now and Maintenance.

- They sit below the list's own items, in a quieter tone, two lines at most; the whole text is
  in the tooltip. A list with nothing unticked still shows them.
- They cannot be ticked, edited, dragged or deleted, signed in or out. They are never written
  into `tasks.md`, and no change on the page counts them.
- They change when the next report arrives. A reporter that goes silent keeps its items and
  gets its yellow line in Maintenance. An empty report clears them.
- A key that names no list in `tasks.md` shows a notice under the grid. With no `tasks.md`, or
  one that cannot be read, there is no notice of it.

## The Lists page

Signed in, two small icons sit below the last list (with no lists, at the foot of the right
column): **+** asks for a name and adds a new, empty `##` list at the end of the file, and the
markdown icon opens `/lists`: the whole file in a text box, with a Save button. Signed out,
neither shows; `/lists` is still readable at its address. With no
`tasks.md`, the box holds the format as an HTML comment and an empty `## Today`; nothing is
written until Save. `/tasks.md` serves the file as it is, to read or download.

Reading needs no password. Save needs the edit session (the pencil on the page). With no
`JIKIDO_EDIT_PASSWORD`, the box is read-only. Save writes the box as typed, with line endings
written as `\n`; the file is at most 1 MB.

## Never overwrite an unseen change

The page fills the box with the file and remembers a fingerprint (SHA-256) of it as read. If the
file has changed since, say by a hand edit, Save is refused with a notice and the box keeps what
you typed, so nothing is lost. **Load the current file** replaces the box with the file as it is
now. Copy what you need first.

## The daily reset

Once a day, at 04:00 in the page's time zone (`header: timezone`), the lists roll:

- every ticked `#daily` item is unticked, and its sub-items stay as they are;
- every other ticked item is removed, with its indented lines, sub-items included;
- under an unticked item, a ticked sub-item is removed with its own notes, or unticked if it is
  `#daily`;
- unticked items and sub-items stay.

Nothing else in the file changes. `lists: {reset: "06:30"}` in `page.yaml` changes the time.

The last reset is recorded in `lists-reset.json` in the data folder, outside the markdown. The
service checks every minute and when it starts. A reset is owed when the latest reset time at or
before now is later than the recorded one, so a service down across 04:00 resets once when it
starts, and down for three days it still resets once. With no record, say on the first start,
the service records the time and resets nothing.

## A file that cannot be read

If `tasks.md` is not UTF-8 text, or is not a file, a notice shows under the grid and the list
widgets are absent. `/lists` still opens it as text. A reset never rewrites a file it could not
read. The reset stays owed and runs once the file can be read again.
