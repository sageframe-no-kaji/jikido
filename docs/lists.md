# The lists: `tasks.md`

The lists are one markdown file, `tasks.md`, in the data folder beside `page.yaml`. Each `##`
section is one list, shown on the page as a widget. The file is plain GitHub checklist markdown,
so any editor can open it in place, and the page can open it too: **Lists** in the menu.

```markdown
## Today
- [ ] stretch #daily
- [ ] call the plumber
  ask about the boiler too

## Sageframe next
- [ ] write the jikido README
```

## The format

- Each `##` heading starts a list, named by its heading text.
- An item is a `- [ ] text` or `- [x] text` line at the start of a line, inside a list. `[X]`
  counts as ticked too.
- An item whose last word is `#daily` repeats daily. The page does not show the `#daily`.
- An indented line directly below an item belongs to that item. It is kept with the item and not
  shown.
- Everything else stays exactly as written and is never shown: prose, other bullets, `###`
  headings, blank lines, frontmatter, anything before the first `##`. A checklist line before
  the first `##` belongs to no list.

Jikidō keeps every line. A file read and written back unchanged is the same bytes, and every
write changes only the lines it means to change.

## On the page

Each list is a widget, on the right by default, in the order of the file. The widget shows the
list's heading and its unticked items in file order. Ticked items stay in the file until the
reset, but the page does not show them, so a box ticked in an editor is gone from the page
within 30 seconds. A list with nothing unticked shows its heading only.

`widgets:` in `page.yaml` places a list anywhere, as `list:<key>`: the heading in lower case with
its words joined by `-`, so `## Sageframe next` is `list:sageframe-next`. A second list with the
same heading takes `-2`. See [`page.yaml`](page.md#widgets).

## The Lists page

**Lists** in the menu opens `/lists`: the whole file in a text box, with a Save button. With no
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

- every ticked `#daily` item is unticked;
- every other ticked item is removed, with its indented lines;
- unticked items stay.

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
