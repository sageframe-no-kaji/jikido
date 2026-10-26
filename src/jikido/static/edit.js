// Edit mode: sign in once, then drag panes and items, and add, rename or remove groups.
// Every change is one small write to page.yaml; the server answers with the grid redrawn.

function editMode() {
  return {
    editing: false,
    signedIn: false,
    asking: false,
    password: "",
    error: "",
    init() {
      this.signedIn = this.$el.dataset.signedIn === "true";
    },
    toggle() {
      if (this.signedIn) return this.start();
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
        this.start();
      } else {
        this.error = response.status === 503 ? "editing is off" : "wrong password";
      }
    },
    async signOut() {
      await fetch("/session", { method: "DELETE" });
      this.signedIn = false;
      this.stop();
    },
    start() {
      this.editing = true;
      document.body.classList.add("editing");
      loadGrid(true);
    },
    stop() {
      this.editing = false;
      document.body.classList.remove("editing");
      loadGrid(false);
    },
  };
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
}

async function send(operation, body) {
  const grid = document.querySelector("#grid .grid");
  body.version = grid ? grid.dataset.version : "";
  const response = await fetch("/edit/" + operation, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (response.status === 401) return window.location.reload();
  swapGrid(await response.text());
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
  }
});

document.addEventListener("alpine:init", () => window.Alpine.data("editMode", editMode));
