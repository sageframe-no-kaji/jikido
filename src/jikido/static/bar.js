// The bar: filter the page's items as you type; Enter opens the top match or searches.
// The rule matches src/jikido/match.py, and both run against tests/match_cases.json.
// Nothing here calls the server. A query starting with @ asks for a device instead.

function rank(items, query) {
  const needle = query.trim().toLowerCase();
  if (!needle) return [];
  const tiers = [[], [], []];
  for (const item of items) {
    if (item.url === null) continue;
    const title = item.title.toLowerCase();
    if (title === needle) tiers[0].push(item);
    else if (title.startsWith(needle)) tiers[1].push(item);
    else if (title.includes(needle)) tiers[2].push(item);
  }
  return tiers.flatMap((tier) => tier.sort(byTitle));
}

function byTitle(a, b) {
  const [x, y] = [a.title.toLowerCase(), b.title.toLowerCase()];
  if (x !== y) return x < y ? -1 : 1;
  return a.key < b.key ? -1 : a.key > b.key ? 1 : 0;
}

// Devices, for a query after @: title in the same three tiers, then a substring of kind or where.
function rankDevices(devices, query) {
  const needle = query.trim().toLowerCase();
  if (!needle) return [];
  const tiers = [[], [], [], []];
  for (const device of devices) {
    if (device.status !== null && device.status !== "active") continue;
    const title = device.title.toLowerCase();
    if (title === needle) tiers[0].push(device);
    else if (title.startsWith(needle)) tiers[1].push(device);
    else if (title.includes(needle)) tiers[2].push(device);
    else if ([device.kind, device.where].some((f) => (f || "").toLowerCase().includes(needle))) {
      tiers[3].push(device);
    }
  }
  return tiers.flatMap((tier) => tier.sort(byTitle));
}

// Python's quote_plus: spaces as +, and !'()* escaped too.
function quotePlus(text) {
  return encodeURIComponent(text)
    .replace(/[!'()*]/g, (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase())
    .replace(/%20/g, "+");
}

function resolve(items, query, search, devices = []) {
  const text = query.trim();
  if (!text) return null;
  if (text.startsWith("@")) {
    const ranked = rankDevices(devices, text.slice(1));
    return ranked.length ? ranked[0].url : null;
  }
  if (!text.startsWith("!")) {
    const ranked = rank(items, text);
    if (ranked.length) return ranked[0].url;
  }
  if (!search) return null;
  return search.replace("{query}", quotePlus(text));
}

function bar() {
  return {
    q: "",
    selected: 0,
    copied: null,
    init() {
      this.q = this.$el.dataset.query || "";
      // The bar stays hidden until you type. A printable key pressed anywhere on the page,
      // outside another field and outside edit mode, lands in the bar.
      document.addEventListener("keydown", (event) => {
        if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
        if (event.key.length !== 1 || document.body.classList.contains("editing")) return;
        const target = event.target;
        if (target.closest && target.closest("input, textarea, select, [contenteditable]")) return;
        if (event.key === " " && target.closest && target.closest("a[href], button, summary")) return;
        this.$refs.input.focus();
      });
      // Outside edit mode the bar keeps the focus: on load (Safari ignores autofocus), and
      // whenever a click takes it anywhere but an interactive control or the menu.
      const input = this.$refs.input;
      const keep = () => {
        if (document.body.classList.contains("editing")) return;
        const active = document.activeElement;
        if (active && active.closest("a[href], button, input, textarea, select, dialog, details, [contenteditable], [tabindex]")) {
          return;
        }
        input.focus({ preventScroll: true });
      };
      input.addEventListener("blur", () => setTimeout(keep, 0));
      document.addEventListener("click", () => setTimeout(keep, 0));
      keep();
    },
    read(id) {
      const source = document.getElementById(id);
      return source ? JSON.parse(source.textContent) : [];
    },
    items() {
      return this.read("jikido-items");
    },
    devices() {
      return this.read("jikido-devices");
    },
    get results() {
      const text = this.q.trim();
      if (text.startsWith("!")) return [];
      if (text.startsWith("@")) return rankDevices(this.devices(), text.slice(1)).slice(0, 8);
      return rank(this.items(), this.q).slice(0, 8);
    },
    // A result's lighter text: a device's kind, where and address, or an item's host.
    detail(item) {
      if (this.copied === item.key) return "copied";
      return item.line !== undefined ? item.line : item.host || "";
    },
    // Enter or a click on a device with no url: copy its address, and say so on its line.
    choose(item, event) {
      if (item.url) return;
      if (event) event.preventDefault();
      if (!item.address || !navigator.clipboard) return;
      navigator.clipboard.writeText(item.address).then(() => {
        this.copied = item.key;
      });
    },
    move(step) {
      const count = this.results.length;
      if (count) this.selected = (this.selected + step + count) % count;
    },
    go() {
      const chosen = this.results[this.selected];
      if (chosen && !chosen.url) return this.choose(chosen);
      const url = chosen
        ? chosen.url
        : resolve(this.items(), this.q, this.$el.dataset.search, this.devices());
      if (url) window.location.href = url;
    },
  };
}

if (typeof module !== "undefined") module.exports = { rank, rankDevices, resolve };
if (typeof document !== "undefined") {
  document.addEventListener("alpine:init", () => window.Alpine.data("bar", bar));
}
