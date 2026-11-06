// The next message (ho-02.6): the arrow after the header's message steps this browser on to the
// next one in the file. The steps are kept with the slot they were taken in, in local storage
// when there is any, and sent with every header fetch, so the 30 s refresh keeps them. The
// server counts them only in that slot, so the next slot puts every browser back on schedule.
// Nothing here writes to the server.

const KEY = "jikido-message";
let kept = { slot: null, skip: 0 }; // without storage, as in a private window, until a reload

function load() {
  try {
    const stored = JSON.parse(localStorage.getItem(KEY));
    if (stored && Number.isInteger(stored.skip)) kept = stored;
  } catch (error) {
    // No storage, or nothing readable in it: keep the steps in the page.
  }
  return kept;
}

function save(value) {
  kept = value;
  try {
    localStorage.setItem(KEY, JSON.stringify(value));
  } catch (error) {
    // No storage: the steps last until a reload.
  }
}

// The slot the header shows now, or null with messages off.
function shownSlot() {
  const message = document.querySelector("#header .message");
  return message ? message.dataset.slot : null;
}

// The steps for the slot the header shows; a count from an earlier slot is dropped.
function steps() {
  const slot = shownSlot();
  const stored = load();
  if (slot === null || stored.slot === slot) return stored;
  save({ slot, skip: 0 });
  return kept;
}

document.addEventListener("htmx:configRequest", (event) => {
  if (event.detail.elt.id !== "header") return;
  const { slot, skip } = steps();
  if (slot !== null && skip > 0) {
    event.detail.parameters.skip = skip;
    event.detail.parameters.slot = slot;
  }
});

document.addEventListener("click", (event) => {
  if (!event.target.closest || !event.target.closest("#header .message .next")) return;
  const { slot, skip } = steps();
  save({ slot, skip: skip + 1 });
  window.htmx.trigger("#header", "jikido-next");
});

// On load, a browser that has stepped on in this slot fetches its message at once.
document.addEventListener("DOMContentLoaded", () => {
  if (steps().skip > 0) window.htmx.trigger("#header", "jikido-next");
});
