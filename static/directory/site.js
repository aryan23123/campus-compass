(() => {
  const navToggle = document.querySelector(".nav-toggle");
  const headerLinks = document.querySelector("#header-links");
  const navBreakpoint = window.matchMedia("(max-width: 820px)");

  if (navToggle && headerLinks) {
    const syncNavigation = () => {
      if (navBreakpoint.matches) {
        navToggle.hidden = false;
        headerLinks.hidden = navToggle.getAttribute("aria-expanded") !== "true";
      } else {
        navToggle.hidden = true;
        navToggle.setAttribute("aria-expanded", "false");
        headerLinks.hidden = false;
      }
    };

    navToggle.addEventListener("click", () => {
      const expanded = navToggle.getAttribute("aria-expanded") === "true";
      navToggle.setAttribute("aria-expanded", String(!expanded));
      headerLinks.hidden = expanded;
    });
    headerLinks.addEventListener("click", (event) => {
      if (event.target.closest("a") && navBreakpoint.matches) {
        navToggle.setAttribute("aria-expanded", "false");
        headerLinks.hidden = true;
      }
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && navBreakpoint.matches && navToggle.getAttribute("aria-expanded") === "true") {
        navToggle.setAttribute("aria-expanded", "false");
        headerLinks.hidden = true;
        navToggle.focus();
      }
    });
    navBreakpoint.addEventListener("change", syncNavigation);
    syncNavigation();
  }

  document.querySelectorAll("[data-password-toggle]").forEach((toggle) => {
    const input = document.getElementById(toggle.getAttribute("aria-controls"));
    if (!input) return;

    toggle.hidden = false;
    toggle.setAttribute("aria-pressed", "false");
    toggle.addEventListener("click", () => {
      const visible = input.type === "password";
      input.type = visible ? "text" : "password";
      toggle.textContent = visible ? "Hide" : "Show";
      toggle.setAttribute("aria-label", visible ? "Hide password" : "Show password");
      toggle.setAttribute("aria-pressed", String(visible));
    });
  });

  const search = document.querySelector("#directory-search");
  const cards = [...document.querySelectorAll(".listing-card")];
  const noResults = document.querySelector("#no-results");
  const resultCount = document.querySelector("#result-count");

  if (search && cards.length) {
    search.addEventListener("input", () => {
      const query = search.value.trim().toLocaleLowerCase();
      let visible = 0;
      cards.forEach((card) => {
        const matches = (card.dataset.search || "").toLocaleLowerCase().includes(query);
        card.hidden = !matches;
        if (!matches) card.open = false;
        if (matches) visible += 1;
      });
      if (resultCount) resultCount.textContent = `${visible} listed`;
      if (noResults) noResults.hidden = visible !== 0;
    });
  }

  const mobile = window.matchMedia("(max-width: 680px)");
  cards.forEach((card) => {
    card.addEventListener("toggle", () => {
      if (!mobile.matches || !card.open) return;
      cards.forEach((other) => { if (other !== card) other.open = false; });
    });
  });

  const scene = document.querySelector("[data-parallax]");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (scene && !reduceMotion.matches) {
    let frame = 0;
    scene.addEventListener("pointermove", (event) => {
      if (event.pointerType === "touch") return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const bounds = scene.getBoundingClientRect();
        const x = (event.clientX - bounds.left) / bounds.width - 0.5;
        const y = (event.clientY - bounds.top) / bounds.height - 0.5;
        scene.style.setProperty("--tilt-x", `${x * 3}deg`);
        scene.style.setProperty("--tilt-y", `${y * -2}deg`);
      });
    });
    scene.addEventListener("pointerleave", () => {
      scene.style.setProperty("--tilt-x", "0deg");
      scene.style.setProperty("--tilt-y", "0deg");
    });
    window.addEventListener("scroll", () => {
      scene.style.setProperty("--scroll-depth", `${Math.min(window.scrollY * 0.025, 12)}px`);
    }, { passive: true });
  }

  const addRow = document.querySelector("#add-timetable-row");
  if (addRow) {
    addRow.addEventListener("click", () => {
      const count = document.querySelector("#row-count");
      const template = document.querySelector("#timetable-row-template");
      const container = document.querySelector("#rows-container");
      const index = Number(count.value);
      if (index >= 60) {
        addRow.disabled = true;
        return;
      }
      const fragment = template.content.cloneNode(true);
      fragment.querySelectorAll("*").forEach((element) => {
        if (element.id) element.id = element.id.replaceAll("__INDEX__", index);
        if (element.name) element.name = element.name.replaceAll("__INDEX__", index);
        if (element.htmlFor) element.htmlFor = element.htmlFor.replaceAll("__INDEX__", index);
      });
      fragment.querySelector("legend").textContent = `Class ${index + 1}`;
      container.append(fragment);
      count.value = String(index + 1);
      if (index + 1 >= 60) addRow.disabled = true;
    });
  }
})();
