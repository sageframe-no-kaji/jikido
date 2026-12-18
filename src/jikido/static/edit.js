// Edit mode: sign in once, then drag panes and items; add, rename or remove groups; add items
// and links with a group's plus; edit an item and its icon; place or dismiss new services;
// change the header, its logo and the messages; add and remove pages in the menu.
// Every change is one small write; the server answers with the grid redrawn.

function editMode() {
  return {
    editing: false,
    signedIn: false,
    asking: false,
    // Signing in from a list's square makes the lists editable and leaves the grid as it is.
    startAfter: true,
    password: "",
    error: "",
    init() {
      this.signedIn = this.$el.dataset.signedIn === "true";
    },
    toggle() {
      if (this.signedIn) return this.start();
      this.ask(true);
    },
    ask(startAfter) {
      if (this.signedIn) return;
      this.startAfter = startAfter;
      this.asking = true;
      this.$nextTick(() => this.$refs.password && this.$refs.password.focus());
    },
    async signIn() {
      const response = await fetch("/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: this.password }),
      });
      this.password = "";
      if (response.ok) {
        this.signedIn = true;
        this.asking = false;
        this.error = "";
        sessionChanged();
        if (this.startAfter) this.start();
      } else {
        this.error = response.status === 503 ? "editing is off" : "wrong password";
      }
    },
    async signOut() {
      await fetch("/session", { method: "DELETE" });
      this.signedIn = false;
      sessionChanged();
      this.stop();
    },
    start() {
      this.editing = true;
      document.body.classList.add("editing");
      loadGrid(true);
    },
    openDialog(url) {
      openDialog(url);
    },
    stop() {
      this.editing = false;
      document.body.classList.remove("editing");
      loadGrid(false);
    },
  };
}

// Signing in or out redraws the side columns, so the list widgets offer their actions or not.
function sessionChanged() {
  document.body.dispatchEvent(new Event("jikido-session"));
}

async function loadGrid(editing) {
  const response = await fetch("/partials/grid" + (editing ? "?edit=1" : ""));
  swapGrid(await response.text());
}

function swapGrid(html) {
  const grid = document.getElementById("grid");
  grid.innerHTML = html;
  window.htmx.process(grid);
  if (document.body.classList.contains("editing")) attachSortables(grid);
  countNew(grid);
}

// The pencil's count of new services follows the grid.
function countNew(root) {
  const grid = root.querySelector(".grid");
  const count = document.querySelector(".corner .count");
  if (!grid || !count) return;
  const n = Number(grid.dataset.newCount);
  count.textContent = n;
  count.hidden = n === 0;
}

// One write; true when it landed, false when it was refused (the grid then shows why).
async function send(operation, body, form = null) {
  const grid = document.querySelector("#grid .grid");
  body.version = form ? form.dataset.version : grid ? grid.dataset.version : "";
  const response = await fetch("/edit/" + operation, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (response.status === 401) {
    window.location.reload();
    return false;
  }
  if (!response.ok) {
    if (form) {
      const failure = response.status === 422 ? (await response.json()).detail?.[0] : null;
      if (failure?.loc?.includes("cameras")) {
        form.querySelector(".camera-settings").open = true;
        const field = failure.loc.at(-1);
        const messages = {
          relay: "Enter an HTTP or HTTPS address without credentials, a query or a fragment.",
          stream: "Use letters, numbers, spaces, dots, dashes or underscores for the stream ID.",
          name: "Give each camera a name.",
          cameras: "Use a different stream ID for each camera.",
        };
        settingsError(form, messages[field] || "Check the camera settings.");
      } else settingsError(form, "Could not save settings. Check the fields and try again.");
    }
    return false;
  }
  swapGrid(await response.text());
  if (form && response.headers.get("X-Jikido-Refused")) {
    settingsError(form, document.querySelector("#grid .notice").textContent);
  }
  return response.ok && !response.headers.get("X-Jikido-Refused");
}

// The plus list, the item editor and the settings come from the server as HTML.
async function openDialog(url) {
  const dialog = document.getElementById("editor-dialog");
  const response = await fetch(url);
  if (response.status === 401) return window.location.reload();
  if (!response.ok) return;
  dialog.innerHTML = await response.text();
  const settings = dialog.querySelector("form.settings");
  if (settings) settings.dataset.original = JSON.stringify(cameraSettings(settings));
  if (!dialog.open) dialog.showModal();
  const fields = dialog.querySelectorAll(".picker-filter, input:not([type=hidden]), textarea");
  const first = [...fields].find((field) => !field.closest("[hidden], details:not([open])"));
  if (first) first.focus();
}

function closeDialog() {
  const dialog = document.getElementById("editor-dialog");
  if (dialog && dialog.open) dialog.close();
}

function filterPicker(input) {
  const needle = input.value.trim().toLowerCase();
  for (const row of input.closest("dialog").querySelectorAll(".picker li")) {
    row.hidden = needle !== "" && !row.dataset.match.includes(needle);
  }
}

function number(text) {
  return text.trim() === "" ? null : Number(text);
}

function cameraSettings(form) {
  const feeds = Array.from(form.querySelectorAll(".camera-row"), row => ({
    name: row.querySelector('[name="camera-name"]').value.trim(),
    stream: row.querySelector('[name="camera-stream"]').value.trim(),
  }));
  return feeds.length ? { relay: form.elements.relay.value.trim(), feeds } : null;
}

function settingsError(form, message) {
  const error = form.querySelector(".dialog-error");
  error.hidden = false;
  error.textContent = message;
}

document.addEventListener("invalid", event => {
  const section = event.target.closest(".camera-settings");
  if (section) section.open = true;
}, true);

document.addEventListener("click", event => {
  const button = event.target.closest("[data-add-camera], [data-remove-camera]");
  if (!button) return;
  const section = button.closest(".camera-settings");
  const rows = section.querySelector("[data-feeds]");
  if (button.hasAttribute("data-add-camera")) {
    rows.append(section.querySelector("template").content.cloneNode(true));
    rows.lastElementChild.querySelector("input").focus();
  } else {
    button.closest(".camera-row").remove();
    if (!rows.children.length) section.querySelector('[name="relay"]').value = "";
    section.querySelector("[data-add-camera]").focus();
  }
  section.querySelector("summary .hint").textContent = rows.children.length || "Off";
});

async function submitForm(form) {
  const data = form.dataset;
  const field = (name) => (form.elements[name] ? form.elements[name].value : "");
  if (data.form === "add-link") {
    const at = { col: Number(data.col), index: Number(data.index) };
    if (await send("add-link", { ...at, title: field("title"), url: field("url") })) closeDialog();
  } else if (data.form === "edit-item") {
    const edit = { key: data.key, title: field("title"), url: field("url"), note: field("note") };
    if (await send("edit-item", edit)) {
      closeDialog();
    }
  } else if (data.form === "settings") {
    const header = {
      name: field("name"),
      calendar: field("calendar"),
      timezone: field("timezone"),
      latitude: number(field("latitude")),
      longitude: number(field("longitude")),
      units: field("units"),
      messages: form.elements.messages.checked,
      message_every: number(field("message_every")),
    };
    const cameras = cameraSettings(form);
    if (!cameras && field("relay").trim()) {
      form.querySelector(".camera-settings").open = true;
      return settingsError(form, "Add a camera or clear the go2rtc address.");
    }
    const changed = JSON.stringify(cameras) !== form.dataset.original;
    if (changed) header.cameras = cameras;
    if (!(await send("header", header, form))) return;
    form.dataset.version = document.querySelector("#grid .grid").dataset.version;
    const text = field("text");
    if (text !== form.elements.text.defaultValue) {
      const body = { messages_version: field("messages_version"), text };
      if (!(await send("messages", body))) return settingsError(form, "Messages changed. Reopen Settings to review them.");
    }
    if (changed) return window.location.reload();
    window.htmx.ajax("GET", "/partials/header", "#header");
    closeDialog();
  }
}

function attachSortables(root) {
  for (const column of root.querySelectorAll(".grid.edit .column")) {
    window.Sortable.create(column, {
      group: "panes",
      draggable: ".pane",
      handle: "h2",
      filter: ".tool",
      preventOnFilter: false,
      animation: 150,
      forceFallback: true,
      onEnd(event) {
        if (event.from === event.to && event.oldDraggableIndex === event.newDraggableIndex) return;
        send("move-pane", {
          from_col: Number(event.from.dataset.col),
          from_index: event.oldDraggableIndex,
          to_col: Number(event.to.dataset.col),
          to_index: event.newDraggableIndex,
        });
      },
    });
  }
  for (const list of root.querySelectorAll(".grid.edit .pane ul")) {
    window.Sortable.create(list, {
      group: "items",
      filter: ".tool",
      preventOnFilter: false,
      animation: 150,
      forceFallback: true,
      onEnd(event) {
        if (event.from === event.to && event.oldIndex === event.newIndex) return;
        send("move-item", {
          key: event.item.dataset.key,
          from_col: Number(event.from.dataset.col),
          from_index: Number(event.from.dataset.index),
          from_pos: event.oldIndex,
          to_col: Number(event.to.dataset.col),
          to_index: Number(event.to.dataset.index),
          to_pos: event.newIndex,
        });
      },
    });
  }
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-edit]");
  if (!button) return;
  event.preventDefault();
  const data = button.dataset;
  const at = { col: Number(data.col), index: Number(data.index || 0) };
  if (data.edit === "add-group") {
    const title = window.prompt("New group");
    if (title) send("add-group", { col: at.col, title });
  } else if (data.edit === "rename-group") {
    const title = window.prompt("Rename group", data.title);
    if (title && title !== data.title) send("rename-group", { ...at, title });
  } else if (data.edit === "remove-group") {
    if (window.confirm(`Remove the group ${data.title}? Its items stay findable in the bar.`)) {
      send("remove-group", at);
    }
  } else if (data.edit === "remove-item") {
    send("remove-item", { ...at, pos: Number(data.pos), key: data.key });
  } else if (data.edit === "add-item") {
    openDialog(`/partials/picker?col=${at.col}&index=${at.index}`);
  } else if (data.edit === "edit-item") {
    openDialog(`/partials/item?key=${encodeURIComponent(data.key)}`);
  }
});

document.addEventListener("click", async (event) => {
  if (!event.target.closest("#editor-dialog")) return;
  const pick = event.target.closest("[data-pick]");
  const remove = event.target.closest("[data-delete-link]");
  if (event.target.closest("[data-close]")) {
    closeDialog();
  } else if (pick) {
    const at = { col: Number(pick.dataset.col), index: Number(pick.dataset.index) };
    if (await send("add-item", { ...at, key: pick.dataset.pick })) closeDialog();
  } else if (remove) {
    const key = remove.dataset.deleteLink;
    if (window.confirm("Delete this link from every group and from the bookmarks?")) {
      if (await send("delete-link", { key })) closeDialog();
    }
  }
});

document.addEventListener("input", (event) => {
  if (event.target.matches(".picker-filter")) filterPicker(event.target);
  if (event.target.matches(".icon-filter")) searchIcons(event.target);
});

// The icon picker: search as you type, a click sets the icon, a file uploads one. In the
// settings' logo row it searches the dataset's own icons only, and a click sets the logo.
let iconTimer = null;
function searchIcons(input) {
  clearTimeout(iconTimer);
  iconTimer = setTimeout(async () => {
    const query = new URLSearchParams(
      "logo" in input.dataset ? { logo: 1, q: input.value } : { key: input.dataset.key, q: input.value },
    );
    const response = await fetch("/partials/icons?" + query);
    if (response.ok) input.parentElement.querySelector(".icon-found").innerHTML = await response.text();
  }, 150);
}

// The logo is written on its own, against the grid's version; the answer is the logo row.
// The header redraws, and the grid with it, so the next write carries the new version.
async function setLogo(logo) {
  const grid = document.querySelector("#grid .grid");
  const response = await fetch("/edit/logo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ version: grid ? grid.dataset.version : "", logo }),
  });
  if (response.status === 401) return window.location.reload();
  const row = document.querySelector("#editor-dialog [data-logo-row]");
  if (row) row.outerHTML = await response.text();
  window.htmx.ajax("GET", "/partials/header", "#header");
  await loadGrid(true);
  const settings = document.querySelector("#editor-dialog form.settings");
  if (settings && !response.headers.get("X-Jikido-Refused")) {
    settings.dataset.version = document.querySelector("#grid .grid").dataset.version;
  }
}

function openLogoPicker(button) {
  const picker = button.closest("[data-logo-row]").querySelector(".logo-picker");
  picker.hidden = false;
  const input = picker.querySelector(".icon-filter");
  input.focus();
  searchIcons(input);
}

async function setIcon(key, icon) {
  if (await send("set-icon", { key, icon })) openDialog(`/partials/item?key=${encodeURIComponent(key)}`);
}

document.addEventListener("click", (event) => {
  const choice = event.target.closest("#editor-dialog [data-set-icon]");
  if (choice) setIcon(choice.dataset.key, choice.dataset.setIcon);
  const logo = event.target.closest("#editor-dialog [data-set-logo]");
  if (logo) setLogo(logo.dataset.setLogo);
  const change = event.target.closest("#editor-dialog [data-change-logo]");
  if (change) openLogoPicker(change);
  const dismiss = event.target.closest("[data-dismiss]");
  if (dismiss) send("dismiss", { key: dismiss.dataset.dismiss });
});

document.addEventListener("change", async (event) => {
  const place = event.target.closest("select[data-place]");
  if (place && place.value) {
    const [col, index] = place.value.split(":").map(Number);
    send("add-item", { key: place.dataset.place, col, index });
  }
  const upload = event.target.closest("input[data-upload-icon]");
  if (upload && upload.files.length) {
    const file = upload.files[0];
    const key = upload.dataset.uploadIcon;
    const query = new URLSearchParams({ key, name: file.name });
    const response = await fetch("/edit/icon?" + query, { method: "POST", body: file });
    if (response.status === 401) return window.location.reload();
    const stored = response.headers.get("X-Jikido-Icon");
    if (stored) return setIcon(key, stored);
    upload.closest("dialog").querySelector(".icon-found").innerHTML = await response.text();
  }
  const logo = event.target.closest("input[data-upload-logo]");
  if (logo && logo.files.length) {
    const file = logo.files[0];
    logo.value = "";
    const query = new URLSearchParams({ logo: 1, name: file.name });
    const response = await fetch("/edit/icon?" + query, { method: "POST", body: file });
    if (response.status === 401) return window.location.reload();
    const stored = response.headers.get("X-Jikido-Icon");
    if (stored) return setLogo(stored);
    logo.closest(".logo-picker").querySelector(".icon-found").innerHTML = await response.text();
  }
});

document.addEventListener("keydown", (event) => {
  // Enter in the plus list's filter adds the first entry still showing.
  if (event.key !== "Enter" || !event.target.matches(".picker-filter")) return;
  event.preventDefault();
  const first = [...event.target.closest("dialog").querySelectorAll(".picker li")].find(
    (row) => !row.hidden,
  );
  if (first) first.querySelector("[data-pick]").click();
});

document.addEventListener("submit", (event) => {
  const form = event.target.closest("#editor-dialog form[data-form]");
  if (!form) return;
  event.preventDefault();
  submitForm(form);
});

document.addEventListener("alpine:init", () => window.Alpine.data("editMode", editMode));

// Pages from the menu, in edit mode: the + takes an HTML file and asks for its menu name,
// filled with the page's own title; an × removes an uploaded page. Both answer with the menu.
let pendingPage = null;

async function titleOf(file) {
  const head = (await file.slice(0, 8192).text()).match(/<title>\s*([^<]*?)\s*<\/title>/i);
  const text = head ? new DOMParser().parseFromString(head[1], "text/html").body.textContent : "";
  return text.trim() || file.name.replace(/\.html?$/i, "");
}

function swapMenu(html) {
  const menu = document.querySelector(".corner .menu");
  if (menu) menu.outerHTML = html;
}

function openPageName(name) {
  const add = document.querySelector(".corner .menu-add");
  if (!add) return;
  const input = document.createElement("input");
  input.type = "text";
  input.className = "page-name";
  input.value = name;
  input.setAttribute("aria-label", "Menu name of the page");
  input.setAttribute("enterkeyhint", "done");
  add.hidden = true;
  add.before(input);
  input.focus();
  input.select();
}

function closePageName(input) {
  pendingPage = null;
  const add = input.parentElement.querySelector(".menu-add");
  if (add) add.hidden = false;
  input.remove();
}

async function uploadPage(input) {
  const name = input.value.trim();
  const file = pendingPage;
  if (!name || !file) return closePageName(input);
  input.disabled = true;
  const query = new URLSearchParams({ file: file.name, name });
  const response = await fetch("/edit/page?" + query, { method: "POST", body: file });
  if (response.status === 401) return window.location.reload();
  swapMenu(await response.text());
  if (response.headers.get("X-Jikido-Refused")) {
    // Refused, as for a name already taken: the field comes back with what was typed.
    pendingPage = file;
    openPageName(name);
  } else {
    pendingPage = null;
  }
}

document.addEventListener("change", async (event) => {
  const upload = event.target.closest(".corner input[data-upload-page]");
  if (!upload || !upload.files.length) return;
  pendingPage = upload.files[0];
  upload.value = "";
  openPageName(await titleOf(pendingPage));
});

document.addEventListener("keydown", (event) => {
  const input = event.target;
  if (!input.matches(".corner .page-name")) return;
  if (event.key === "Enter") {
    event.preventDefault();
    uploadPage(input);
  } else if (event.key === "Escape") {
    event.preventDefault();
    closePageName(input);
  }
});

document.addEventListener("focusout", (event) => {
  const input = event.target;
  if (input.matches(".corner .page-name") && !input.disabled) {
    setTimeout(() => input.isConnected && !input.disabled && closePageName(input), 0);
  }
});

document.addEventListener("click", async (event) => {
  const remove = event.target.closest(".corner [data-remove-page]");
  if (!remove) return;
  event.preventDefault();
  if (!window.confirm(`Remove ${remove.dataset.label} from the menu?`)) return;
  const response = await fetch("/edit/page/" + encodeURIComponent(remove.dataset.removePage), {
    method: "DELETE",
  });
  if (response.status === 401) return window.location.reload();
  swapMenu(await response.text());
});
