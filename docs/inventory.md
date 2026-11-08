# The inventory

An inventory is optional. Without one, `page.yaml` holds everything: services, bookmarks and the
hosts to ping ([format](page.md)). With one, another machine pushes Jikidō a list of services,
hosts and devices, and the page draws on it.

The format is Jikidō's own and is written down here in full. Whatever you keep your inventory in,
translate it into these three files before you push. Jikidō never reads your files as you wrote
them. The repository's `examples/inventory/` holds one of each.

## The files

Each file is a YAML mapping with one top-level key, the file's name, holding one entry per
service, host or device, keyed by name.

```yaml
services:
  wiki: {name: wiki, host: cellar, status: active, container: wiki}
```

| File | Push to | Holds |
|---|---|---|
| `services` | `POST /push/inventory/services` | what the page opens and the checker requests |
| `hosts` | `POST /push/inventory/hosts` | the machines the checker pings |
| `devices` | `POST /push/inventory/devices` | everything else on the network; listed on the devices page and found in the bar after `@` |

Each push carries one file as the request body, with the push token as
`Authorization: Bearer <token>`. Jikidō takes no other file name.

## Refused, never ignored

Every field Jikidō takes is listed below, and nothing else is accepted. A push carrying any
other field is refused with a 422 that names the file, the entry and the field:

```text
services.yaml: services.wiki.port: Extra inputs are not permitted
```

A refused push changes nothing: the last good copy stays in use. Jikidō checks its stored copy
again each time it reads it, so a file stored by an older release that no longer matches shows a
notice at the bottom of the page and is not used.

A field joins the format in the release that first acts on it.

## `services`

| Field | Required | Meaning |
|---|---|---|
| `host` | yes | the host it runs on: a key in `hosts`, or a host `page.yaml` declares |
| `status` | yes | only `active` is opened and checked |
| `name` | no | the name in its address: the page opens it at `links.pattern` with `{name}` filled in. No name, no address: it can sit in a group as plain text |
| `container` | no | shown in act-now's where-to-look line |
| `check` | no, default `true` | `false` to leave it unwatched |
| `launcher` | no, default `true` | `false` to keep it out of the bar and the New pane |

A service on a host that is down turns red with it, and act-now shows one line for the host.
Two or more services on one host that is up, failing with the same problem, share one line too.
A service with no `name` is watched through its host alone.

## `hosts`

| Field | Required | Meaning |
|---|---|---|
| `addresses` | no | the addresses to ping, in order. Any one answering is up. None, and the host is not pinged |
| `status` | no | the host is live when this is unset or `active`; any other value, such as `retired`, is not pinged |
| `check` | no, default `true` | `false` for a machine that sleeps, such as a laptop |

A host `page.yaml` declares under `hosts:` takes the page's entry over this one, with a notice.

## `devices`

| Field | Required | Meaning |
|---|---|---|
| `title` | no | the name to show; the key when unset |
| `status` | no | in the bar when unset or `active`; any other value keeps it out of the bar, and the devices page shows the value beside it |
| `address` | no | its network address |
| `kind` | no | what it is, in your words: `printer`, `bulb`, `access point` |
| `where` | no | where it is, in your words: `garage shelf` |
| `url` | no | its own page, if it has one: Enter in the bar and its title on the devices page open it. Written without a scheme it gets `https://`; `javascript:` and `data:` are refused |

With devices pushed, the page's menu links to a devices page at `/devices`. It is one table of every
device, sorted by `where`, and it disappears when no devices are pushed. The bar finds a device
only when the query starts with `@`, by title, `kind` or `where`: `@printer`, `@garage`.
Enter opens the device's `url`. A device without one has its address copied instead.

## Sending it

Any script that can make an HTTP request can push. Build each file in this format from your own
records, then post it:

```sh
curl -fsS -X POST -H "Authorization: Bearer $JIKIDO_PUSH_TOKEN" \
  --data-binary @services.yaml https://jikido.example.net/push/inventory/services
```

Run it from a git hook after each commit that touches your records, and by hand when you want.
A push is the whole file: an entry left out of a push is gone from the page.
