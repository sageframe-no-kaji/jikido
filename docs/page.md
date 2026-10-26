# `page.yaml`

How the page looks. It lives in the data folder and is edited by hand until edit mode exists.
Jikidō reads it on every refresh, so a saved change shows within 30 seconds. A mistake does not
take the page down: Jikidō keeps showing the last good version and prints one line at the
bottom of the page naming the problem. Unknown fields are refused, so a typo is reported.

```yaml
header:
  name: Ada                     # the greeting: "Good morning, Ada"
  logo: logo.svg                # a file in the data folder's icons/
  calendar: https://calendar.example.com/   # where the date links
  timezone: Europe/London       # IANA name; greeting, clock and daily message. Default UTC
  latitude: 51.50               # weather; no location, no weather
  longitude: -0.12
  units: metric                 # or imperial
  messages: true                # the daily message from messages.txt

links:
  domain: example.net
  pattern: "https://{name}.{domain}"     # where an inventory service opens (the default)
  search: "https://search.example.net/search?q={query}"   # where the bar sends no match

columns:                        # the grid: a list of columns, each a list of panes
  - - group: Work
      items: [paperless, notes, vine]
  - - group: Elsewhere
      items: [printer]

bookmarks:                      # anything that is not a service
  vine: {title: Amazon Vine, url: https://www.example.com/vine}

services:                       # services defined here, for anyone with no inventory to push
  printer: {title: Printer, url: http://printer.example.net, host: shelf}

titles:                         # display names, mostly for inventory services
  paperless: Paperless

icons:                          # an MDI name, or a file in the data folder's icons/
  paperless: paperless.svg
  vine: sprout
```

## Items

A group names its items by key: an inventory service's key in `services.yaml`, or a key under
`bookmarks` or `services` here. If a key is used twice, the entry in `page.yaml` wins.

An inventory service opens at `pattern` when it has `launcher: true`, `status: active` and a
`name`. A service with no `name` has no address by name; it can sit in a group as plain text but
the bar cannot open it. Give it a bookmark if it has a page worth opening.

An item's title is `titles[key]`, else its own `title`, else the service's `name`, else its key.
The bar matches on the title: exact, then prefix, then substring, ignoring case; ties are
alphabetical.

An icon is a [Material Design Icons](https://pictogrammers.com/library/mdi/) name without the
`mdi-` prefix, or the name of an SVG, PNG, JPEG, WebP or ICO file in `icons/`. An item with no
icon shows a plain bookmark.

A URL written without a scheme (`example.com/x`) gets `https://`. `javascript:` and `data:` URLs
are refused.
