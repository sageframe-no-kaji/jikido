// Panels: a tap or click on a line opens the whole of it, and a second closes it. Open lines,
// and an open hidden row, stay open when the side column refreshes. Each line gets its own
// click handler, because iOS makes a tap a click only on an element that has one.

const openPanelParts = new Set();

function panelPart(element) {
  const panel = element.closest(".widget.panel");
  const item = element.closest("li[data-key]");
  return `${panel.dataset.panel}\n${item ? item.dataset.key : ""}`;
}

function bindPanels(root) {
  root.querySelectorAll(".widget.panel .lines .line").forEach((line) => {
    const item = line.closest("li");
    if (openPanelParts.has(panelPart(line))) item.classList.add("open");
    line.addEventListener("click", (event) => {
      if (event.target.closest("a")) return;
      item.classList.toggle("open");
      const part = panelPart(line);
      if (item.classList.contains("open")) openPanelParts.add(part);
      else openPanelParts.delete(part);
    });
  });
  root.querySelectorAll(".widget.panel .panel-hidden").forEach((details) => {
    const part = panelPart(details);
    if (openPanelParts.has(part)) details.open = true;
    details.addEventListener("toggle", () => {
      if (details.open) openPanelParts.add(part);
      else openPanelParts.delete(part);
    });
  });
}

window.htmx.onLoad(bindPanels);
