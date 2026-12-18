// Remember folds by widget key, independent of title, side and order. Never store alert text.
// A changed or recurring alert must reopen Act now, even when its title is unchanged.
function widgetVersion(widget) {
  if (!widget.classList.contains("act-now")) return "folded";
  const lines = Array.from(widget.querySelectorAll("li"), (line) => [
    line.dataset.start, line.textContent, line.querySelector("a")?.href,
  ]);
  let hash = 2166136261;
  for (const char of JSON.stringify(lines)) hash = Math.imul(hash ^ char.codePointAt(0), 16777619);
  return String(hash >>> 0);
}

// Browser storage can be refused. In that case start open and remember taps for this page.
const widgetFolds = new Map();
function widgetFold(key, value) {
  const name = "jikido:widget:" + key;
  if (value === undefined) {
    if (widgetFolds.has(key)) return widgetFolds.get(key);
    try {
      return localStorage.getItem(name);
    } catch {
      return null;
    }
  }
  widgetFolds.set(key, value);
  try {
    if (value === null) localStorage.removeItem(name);
    else localStorage.setItem(name, value);
  } catch {
    // The in-memory choice still applies on the next redraw.
  }
}

// Identify a hidden widget on hover and to screen readers, including urgent subjects.
function widgetLabel(title, collapsed, subjects) {
  if (!collapsed) return "Hide " + title;
  const names = Array.from(subjects, (item) => item.textContent).join(", ");
  return "Show " + title + (names ? " (" + names + ")" : "");
}

// Called for the initial page, each HTMX side swap and the HTML returned by list edits.
function bindWidgetEyes(root) {
  for (const eye of root.querySelectorAll(".widget-eye")) {
    const widget = eye.closest(".widget");
    const title = widget.querySelector("h2").textContent;
    const key = eye.dataset.widget;
    const version = widgetVersion(widget);
    const subjects = key === "act-now" ? widget.querySelectorAll(".what") : [];
    function display(collapsed) {
      widget.classList.toggle("collapsed", collapsed);
      eye.setAttribute("aria-expanded", String(!collapsed));
      eye.title = widgetLabel(title, collapsed, subjects);
      eye.setAttribute("aria-label", eye.title);
      eye.firstElementChild.className = collapsed ? "mdi mdi-eye-off-outline" : "mdi mdi-eye-outline";
    }
    const saved = widgetFold(key);
    const folded = saved === version && !widget.querySelector(".notice");
    if (saved && !folded) widgetFold(key, null);
    display(folded);
    eye.hidden = false;
    eye.onpointerdown = (event) => {
      // A tap on an eye must not blur a list field and discard an unfinished edit.
      if (document.activeElement.matches(".widget.list input, .list-name")) event.preventDefault();
    };
    eye.onclick = () => {
      const draft = widget.querySelector(".list-edit, .list-add:not(:placeholder-shown)");
      if (draft) {
        draft.focus();
        return;
      }
      const collapse = !widget.classList.contains("collapsed");
      widgetFold(key, collapse ? version : null);
      display(collapse);
    };
  }
}
