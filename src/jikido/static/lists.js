// The list widgets, signed in: tick (with an undo for 8 s), edit in place, add, delete, drag,
// and Tab or Shift-Tab in the edit field to make an item a sub-item or top-level again.
// Every action is one write carrying the fingerprint of the file the widget was read with. The
// server answers with the widget's side column redrawn, and the other side is fetched again.
// An item is addressed by its list's key, its position among the list's items and, for a
// sub-item, its position among its item's sub-items, ticked items counted.

const UNDO_MS = 8000;
const undos = []; // { id, key, pos, sub, timer }: ticks that can still be undone
let undoCount = 0;
let dragging = false;

// The side columns' 30 s refresh waits while this is true.
function listsBusy() {
  const active = document.activeElement;
  const typing = Boolean(active && active.matches(".widget.list input"));
  return dragging || typing || undos.length > 0;
}

function widgetOf(element) {
  return element.closest(".widget.list[data-editable]");
}

function address(li) {
  return {
    pos: Number(li.dataset.pos),
    sub: li.dataset.sub === undefined ? null : Number(li.dataset.sub),
  };
}

function findWidget(key) {
  return [...document.querySelectorAll(".widget.list[data-editable]")].find(
    (widget) => widget.dataset.key === key,
  );
}

function findItem(widget, pos, sub) {
  if (!widget) return null;
  const top = [...widget.querySelectorAll("ul.items > li.top")].find(
    (li) => Number(li.dataset.pos) === pos,
  );
  if (!top || sub === null) return top || null;
  return [...top.querySelectorAll("li.sub")].find((li) => Number(li.dataset.sub) === sub) || null;
}

// One action. Answers { ok, item } once the column is redrawn, or null when the page reloads.
async function act(action, widget, body) {
  const aside = widget.closest("aside.side");
  const side = aside.id === "side-left" ? "left" : "right";
  const key = widget.dataset.key;
  const response = await fetch("/lists/item/" + action, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, key, side, fingerprint: widget.dataset.fingerprint }),
  });
  if (response.status === 401 || response.status === 403) {
    window.location.reload();
    return null;
  }
  const refused = Boolean(response.headers.get("X-Jikido-Refused"));
  if (response.ok || refused) {
    aside.innerHTML = await response.text();
    window.htmx.process(aside);
    prepare(aside);
  }
  reload(side === "left" ? "right" : "left");
  if (!response.ok && !refused) reload(side);
  return { ok: response.ok && !refused, item: response.headers.get("X-Jikido-Item") };
}

function reload(side) {
  const aside = document.getElementById("side-" + side);
  if (aside) window.htmx.ajax("GET", "/partials/side/" + side, { target: aside, swap: "innerHTML" });
}

// After any redraw of a side column: drag on each list, and the undos back in their places.
function prepare(root) {
  for (const list of root.querySelectorAll(".widget.list[data-editable] ul.items, .widget.list[data-editable] ul.subs")) {
    window.Sortable.create(list, {
      draggable: list.matches(".subs") ? "li.sub" : "li.top",
      filter: "input, button, .undo",
      preventOnFilter: false,
      animation: 150,
      forceFallback: true,
      fallbackTolerance: 4,
      // On a touch screen, press and hold to drag, so a tap stays a tap and a swipe scrolls.
      delay: 250,
      delayOnTouchOnly: true,
      touchStartThreshold: 5,
      onStart() {
        dragging = true;
      },
      onEnd(event) {
        // The click that ends a drag must not open an edit.
        setTimeout(() => (dragging = false), 0);
        if (event.oldDraggableIndex !== event.newDraggableIndex) moved(event.item);
      },
    });
  }
  // iOS Safari makes a tap on plain text a click only for an element with a click handler
  // of its own; a handler on the document is not enough.
  for (const text of root.querySelectorAll(".widget.list[data-editable] li.item > .text")) {
    text.addEventListener("click", () => {
      if (!dragging) openEdit(text.closest("li.item"));
    });
  }
  for (const undo of undos) placeUndo(root, undo);
  for (const [key, under] of addLevels) {
    const field = findWidget(key)?.querySelector(".list-add");
    if (field) setUnder(field, under);
  }
}

// Where a dragged item now sits, as the position it takes among its siblings, hidden ones too.
function moved(li) {
  const widget = widgetOf(li);
  const index = (el) => Number(li.dataset.sub === undefined ? el.dataset.pos : el.dataset.sub);
  const kind = li.dataset.sub === undefined ? "li.top" : "li.sub";
  const siblings = [...li.parentElement.children].filter((el) => el.matches(kind));
  const at = siblings.indexOf(li);
  const own = index(li);
  const next = siblings[at + 1];
  const prev = siblings[at - 1];
  let to;
  if (next) to = index(next) < own ? index(next) : index(next) - 1;
  else to = index(prev) > own ? index(prev) : index(prev) + 1;
  dropUndos(widget.dataset.key);
  act("move", widget, { ...address(li), to });
}

async function tick(li) {
  const widget = widgetOf(li);
  const where = { key: widget.dataset.key, ...address(li) };
  const result = await act("tick", widget, { pos: where.pos, sub: where.sub, done: true });
  if (!result || !result.ok) return;
  const undo = { id: ++undoCount, ...where };
  undo.timer = setTimeout(() => forget(undo), UNDO_MS);
  undos.push(undo);
  placeUndo(document, undo);
}

// "ticked · undo" where the item was: before the first sibling that came after it.
function placeUndo(root, undo) {
  const widget = [...root.querySelectorAll(".widget.list[data-editable]")].find(
    (el) => el.dataset.key === undo.key,
  );
  if (!widget || widget.querySelector(`li.undo[data-undo="${undo.id}"]`)) return;
  let list = widget.querySelector("ul.items");
  if (undo.sub !== null) {
    const parent = findItem(widget, undo.pos, null);
    if (!parent) return;
    list = parent.querySelector("ul.subs");
    if (!list) {
      list = document.createElement("ul");
      list.className = "subs";
      parent.append(list);
    }
  }
  const index = (el) => Number(undo.sub === null ? el.dataset.pos : el.dataset.sub);
  const next = [...list.children].find((el) => el.matches("li.item") && index(el) > (undo.sub ?? undo.pos));
  const li = document.createElement("li");
  li.className = "undo";
  li.dataset.undo = undo.id;
  li.append("ticked · ");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "undo-button";
  button.textContent = "undo";
  li.append(button);
  list.insertBefore(li, next || null);
}

function forget(undo) {
  clearTimeout(undo.timer);
  const at = undos.indexOf(undo);
  if (at >= 0) undos.splice(at, 1);
  for (const li of document.querySelectorAll(`li.undo[data-undo="${undo.id}"]`)) li.remove();
}

// A change that shifts positions in a list leaves its undos pointing at the wrong items.
function dropUndos(key) {
  for (const undo of undos.filter((u) => u.key === key)) forget(undo);
}

async function untick(button) {
  const undo = undos.find((u) => String(u.id) === button.closest("li.undo").dataset.undo);
  if (!undo) return;
  forget(undo);
  const widget = findWidget(undo.key);
  if (widget) await act("tick", widget, { pos: undo.pos, sub: undo.sub, done: false });
}

// Edit in place: the text becomes a field holding the item's delete ×. Enter saves, Esc or a
// click elsewhere cancels.
function openEdit(li) {
  if (li.classList.contains("editing")) return;
  for (const open of document.querySelectorAll(".widget.list li.editing")) closeEdit(open);
  li.classList.add("editing");
  const field = document.createElement("span");
  field.className = "edit-field";
  const input = document.createElement("input");
  input.type = "text";
  input.className = "list-edit";
  input.value = li.dataset.raw;
  input.setAttribute("aria-label", "Edit the item");
  input.setAttribute("enterkeyhint", "done");
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "list-delete";
  remove.title = "Delete";
  remove.setAttribute("aria-label", "Delete the item");
  remove.textContent = "×";
  field.append(input, remove);
  li.querySelector(":scope > .text").after(field);
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
}

function closeEdit(li) {
  li.classList.remove("editing");
  const field = li.querySelector(":scope > .edit-field");
  if (field) field.remove();
}

async function saveEdit(input) {
  const li = input.closest("li.item");
  const text = input.value.trim();
  if (text === "" || text === li.dataset.raw) return closeEdit(li);
  input.disabled = true;
  await act("edit", widgetOf(li), { ...address(li), text });
}

// Tab: a sub-item of the nearest item above. Shift-Tab: top-level again. Typed text goes too.
async function changeLevel(input, outward) {
  const li = input.closest("li.item");
  const widget = widgetOf(li);
  const where = address(li);
  if (outward ? where.sub === null : where.sub !== null || "hasSubs" in li.dataset) return;
  const before = [...li.parentElement.children].slice(0, [...li.parentElement.children].indexOf(li));
  if (!outward && !before.some((el) => el.matches("li.top"))) return;
  const typed = input.value.trim();
  const text = typed && typed !== li.dataset.raw ? typed : null;
  const key = widget.dataset.key;
  dropUndos(key);
  input.disabled = true;
  const result = await act(outward ? "outdent" : "indent", widget, { ...where, text });
  if (!result || !result.ok || !result.item) return;
  const [pos, sub] = result.item.split(":");
  const again = findItem(findWidget(key), Number(pos), sub === undefined ? null : Number(sub));
  if (again) openEdit(again);
}

// The add field's level, by list: Tab puts it under the last item showing, Shift-Tab brings it
// back. It survives redraws, so several sub-items can be typed in a row.
const addLevels = new Map();

function setUnder(field, under) {
  field.classList.toggle("under", under);
  field.placeholder = under ? "add a sub-item" : "add";
  if (under) addLevels.set(widgetOf(field).dataset.key, true);
  else addLevels.delete(widgetOf(field).dataset.key);
}

function addLevel(field, under) {
  if (under && !widgetOf(field).querySelector("ul.items > li.top")) return;
  setUnder(field, under);
}

async function addItem(input) {
  const widget = widgetOf(input);
  const text = input.value.trim();
  if (!text) return;
  input.disabled = true;
  const key = widget.dataset.key;
  const under = input.classList.contains("under");
  const result = await act("add", widget, { text, under });
  const field = findWidget(key)?.querySelector(".list-add");
  if (!field) return;
  if (result && !result.ok) field.value = text; // refused: what was typed is kept
  field.focus();
}

document.addEventListener("click", (event) => {
  const target = event.target;
  if (!target.closest(".widget.list[data-editable]")) return;
  const box = target.closest("button.tick");
  const undo = target.closest("button.undo-button");
  const remove = target.closest("button.list-delete");
  if (box) {
    tick(box.closest("li.item"));
  } else if (undo) {
    untick(undo);
  } else if (remove) {
    const li = remove.closest("li.item");
    dropUndos(widgetOf(li).dataset.key);
    act("delete", widgetOf(li), address(li));
  }
});

// The delete × sits in the field: pressing it must not blur the field and cancel the edit.
document.addEventListener("mousedown", (event) => {
  if (event.target.closest(".widget.list button.list-delete")) event.preventDefault();
});

document.addEventListener("keydown", (event) => {
  const input = event.target;
  if (input.matches(".widget.list .list-add") && event.key === "Enter") {
    event.preventDefault();
    addItem(input);
  } else if (input.matches(".widget.list .list-add") && event.key === "Tab") {
    // Tab never leaves a list field: Safari would take the focus to the address bar.
    event.preventDefault();
    addLevel(input, !event.shiftKey);
  } else if (input.matches(".widget.list .list-edit")) {
    if (event.key === "Enter") {
      event.preventDefault();
      saveEdit(input);
    } else if (event.key === "Escape") {
      event.preventDefault();
      closeEdit(input.closest("li.item"));
    } else if (event.key === "Tab") {
      event.preventDefault();
      changeLevel(input, event.shiftKey);
    }
  }
});

document.addEventListener("focusout", (event) => {
  const input = event.target;
  if (!input.matches(".widget.list .list-edit") || input.disabled) return;
  const li = input.closest("li.item");
  // Wait a moment: a press on the × keeps focus, and Tab's write disables the field first.
  setTimeout(() => {
    if (li.isConnected && document.activeElement !== input && !input.disabled) closeEdit(li);
  }, 0);
});

document.addEventListener("DOMContentLoaded", () => prepare(document));
document.addEventListener("htmx:afterSwap", (event) => {
  if (event.target.matches("aside.side")) prepare(event.target);
});
