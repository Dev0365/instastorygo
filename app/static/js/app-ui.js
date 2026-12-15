(() => {
  "use strict";
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* Mobile sidebar */
  const sidebar = $("#app-sidebar");
  const backdrop = $("#sidebar-backdrop");
  const toggle = $("#sidebar-toggle");
  const closeSidebar = () => {
    sidebar?.classList.remove("is-open");
    backdrop?.classList.remove("is-open");
    document.body.classList.remove("no-scroll");
  };
  toggle?.addEventListener("click", () => {
    const open = !sidebar?.classList.contains("is-open");
    sidebar?.classList.toggle("is-open", open);
    backdrop?.classList.toggle("is-open", open);
    document.body.classList.toggle("no-scroll", open);
    toggle.setAttribute("aria-expanded", String(open));
  });
  backdrop?.addEventListener("click", closeSidebar);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeSidebar();
      $$(".dropdown-menu.is-open").forEach((menu) => menu.classList.remove("is-open"));
    }
  });

  /* Dropdowns */
  $$("[data-dropdown]").forEach((root) => {
    const button = $("[data-dropdown-toggle]", root);
    const menu = $(".dropdown-menu", root);
    if (!button || !menu) return;
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const open = !menu.classList.contains("is-open");
      $$(".dropdown-menu.is-open").forEach((item) => item.classList.remove("is-open"));
      menu.classList.toggle("is-open", open);
      button.setAttribute("aria-expanded", String(open));
    });
  });
  document.addEventListener("click", (event) => {
    if (!event.target.closest("[data-dropdown]")) {
      $$(".dropdown-menu.is-open").forEach((menu) => menu.classList.remove("is-open"));
    }
  });

  /* Modal helpers */
  $$("[data-modal-open]").forEach((button) => {
    button.addEventListener("click", () => {
      const modal = document.getElementById(button.dataset.modalOpen);
      if (!modal) return;
      modal.hidden = false;
      document.body.classList.add("no-scroll");
      $("input, textarea, select, button", modal)?.focus();
    });
  });
  const closeModal = (modal) => {
    modal.hidden = true;
    if (!$$(".modal-backdrop:not([hidden])").length) document.body.classList.remove("no-scroll");
  };
  $$("[data-modal-close]").forEach((button) => {
    button.addEventListener("click", () => {
      const modal = button.closest(".modal-backdrop");
      if (modal) closeModal(modal);
    });
  });
  $$(".modal-backdrop").forEach((modal) => {
    modal.addEventListener("click", (event) => {
      if (event.target === modal) closeModal(modal);
    });
  });

  /* Chart renderer: line and bar charts from data-chart JSON */
  const palette = ["#6D4AFF", "#35D6C4", "#5B6CFF", "#F2B84B", "#F0558A"];
  const svgEl = (name, attrs = {}) => {
    const el = document.createElementNS("http://www.w3.org/2000/svg", name);
    Object.entries(attrs).forEach(([key, value]) => el.setAttribute(key, String(value)));
    return el;
  };
  const renderChart = (box) => {
    let spec;
    try { spec = JSON.parse(box.dataset.chart || "{}"); } catch (_) { return; }
    const values = Array.isArray(spec.values) ? spec.values.map(Number) : [];
    if (!values.length || values.some((value) => !Number.isFinite(value))) return;
    const width = Math.max(640, Math.round(box.clientWidth || 640));
    const height = Number(spec.height) || 220;
    const pad = { top: 14, right: 12, bottom: 26, left: 34 };
    const innerW = width - pad.left - pad.right;
    const innerH = height - pad.top - pad.bottom;
    const max = Math.max(...values, spec.max || 0) || 1;
    const min = Math.min(...values, spec.min || 0);
    const span = max - min || 1;
    const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, class: "chart", role: "img",
      "aria-label": spec.label || "Trend chart" });
    for (let i = 0; i <= 3; i += 1) {
      const y = pad.top + (innerH / 3) * i;
      svg.appendChild(svgEl("line", { x1: pad.left, x2: width - pad.right, y1: y, y2: y,
        stroke: "#E3E7F1", "stroke-width": 1 }));
    }
    const x = (index) => pad.left + (innerW * index) / Math.max(values.length - 1, 1);
    const y = (value) => pad.top + innerH - ((value - min) / span) * innerH;
    if (spec.type === "bar") {
      const barW = Math.max(6, innerW / values.length - 8);
      values.forEach((value, index) => {
        const bx = pad.left + (innerW * index) / values.length + 4;
        const bh = Math.max(2, innerH - ((value - min) / span) * innerH);
        const rect = svgEl("rect", { x: bx, y: pad.top + innerH - bh, width: barW, height: bh,
          rx: 4, fill: palette[index % palette.length], opacity: .9 });
        svg.appendChild(rect);
      });
    } else {
      const points = values.map((value, index) => `${x(index)},${y(value)}`).join(" ");
      const area = `M ${pad.left} ${pad.top + innerH} L ${values.map((value, index) =>
        `${x(index)} ${y(value)}`).join(" L ")} L ${x(values.length - 1)} ${pad.top + innerH} Z`;
      svg.appendChild(svgEl("path", { d: area, fill: "url(#isgArea)", opacity: .9 }));
      svg.appendChild(svgEl("polyline", { points, fill: "none", stroke: palette[0],
        "stroke-width": 2.6, "stroke-linejoin": "round", "stroke-linecap": "round" }));
      values.forEach((value, index) => {
        svg.appendChild(svgEl("circle", { cx: x(index), cy: y(value), r: 3.2,
          fill: "#fff", stroke: palette[0], "stroke-width": 2 }));
      });
    }
    const defs = svgEl("defs");
    const gradient = svgEl("linearGradient", { id: "isgArea", x1: 0, y1: 0, x2: 0, y2: 1 });
    gradient.appendChild(svgEl("stop", { offset: "0%", "stop-color": palette[0], "stop-opacity": .28 }));
    gradient.appendChild(svgEl("stop", { offset: "100%", "stop-color": palette[0], "stop-opacity": 0 }));
    defs.appendChild(gradient);
    svg.insertBefore(defs, svg.firstChild);
    if (Array.isArray(spec.labels) && spec.labels.length) {
      const step = Math.ceil(spec.labels.length / 6);
      spec.labels.forEach((label, index) => {
        if (index % step !== 0 && index !== spec.labels.length - 1) return;
        const anchor = index === 0 ? "start" : index === values.length - 1 ? "end" : "middle";
        const text = svgEl("text", { x: x(index), y: height - 6, "text-anchor": anchor,
          "font-size": 9, fill: "#8791AB" });
        text.textContent = label;
        svg.appendChild(text);
      });
    }
    box.textContent = "";
    box.appendChild(svg);
  };
  $$("[data-chart]").forEach(renderChart);

  /* Filter drawer on small screens */
  $$("[data-filter-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const target = document.getElementById(button.dataset.filterToggle);
      if (!target) return;
      const open = target.hidden;
      target.hidden = !open;
      button.setAttribute("aria-expanded", String(open));
    });
  });

  /* Prompt chips fill the AI composer */
  $$("[data-prompt]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = $("#ai-question");
      if (!input) return;
      input.value = button.dataset.prompt || "";
      input.focus();
    });
  });

  /* Copy buttons */
  $$("[data-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      const value = button.dataset.copy || "";
      try {
        await navigator.clipboard.writeText(value);
        const label = button.textContent;
        button.textContent = "Copied";
        window.setTimeout(() => { button.textContent = label; }, 1400);
      } catch (_) {
        /* Clipboard can be blocked; keep the original label. */
      }
    });
  });

  /* Client-side validation feedback */
  $$("form[data-validate]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!form.checkValidity()) {
        event.preventDefault();
        const invalid = form.querySelector(":invalid");
        invalid?.focus();
        const status = form.querySelector("[data-form-status]");
        if (status) status.textContent = "Please complete the required fields before submitting.";
      }
    });
  });

  /* Auto-submit selects used for filters */
  $$("[data-auto-submit]").forEach((select) => {
    select.addEventListener("change", () => select.form?.submit());
  });

  /* Stack data tables into cards on narrow screens */
  $$(".data-table").forEach((table) => {
    const heads = $$("thead th", table).map((th) => th.textContent.trim());
    if (!heads.length) return;
    table.classList.add("is-stacked");
    table.closest(".table-wrap")?.classList.add("is-stacked");
    $$("tbody tr", table).forEach((row) => {
      Array.from(row.children).forEach((cell, index) => {
        if (!cell.dataset.label) cell.dataset.label = heads[index] || "";
        const text = cell.textContent.trim();
        if ((!text || text === "—") && !cell.querySelector("img,svg,video,a,button")) {
          cell.classList.add("is-empty");
        }
      });
    });
  });

  /* Dismissible alerts */
  $$("[data-dismiss]").forEach((button) => {
    button.addEventListener("click", () => button.closest(".alert")?.remove());
  });

  /* Marketing header: mobile menu and scroll state */
  const header = $("#m-header");
  const menuBtn = $("#m-menu-btn");
  const mobileNav = $("#m-mobile");
  menuBtn?.addEventListener("click", () => {
    const open = !mobileNav?.classList.contains("is-open");
    mobileNav?.classList.toggle("is-open", open);
    menuBtn.setAttribute("aria-expanded", String(open));
    menuBtn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
  });
  const onScroll = () => header?.classList.toggle("is-scrolled", window.scrollY > 8);
  onScroll();
  window.addEventListener("scroll", onScroll, { passive: true });

  /* Toast helper used by inline forms */
  const toast = $("#app-toast");
  window.ISG = {
    toast(message) {
      if (!toast) return;
      toast.textContent = message;
      toast.classList.add("is-open");
      window.setTimeout(() => toast.classList.remove("is-open"), 2600);
    },
  };
})();
