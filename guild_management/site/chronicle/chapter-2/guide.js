(() => {
  "use strict";

  const byId = (id) => document.getElementById(id);
  const sectionNames = { left: "Left grandstand", right: "Right grandstand", riders: "On the track" };
  const sceneSize = { width: 1988, height: 791 };
  // These crops and the portrait coordinates use the same frame of the finish-line photograph.
  const crops = {
    left: { x: 12, y: 113, width: 457, height: 333 },
    right: { x: 1522, y: 113, width: 453, height: 333 },
    riders: { x: 437, y: 69, width: 1098, height: 516 }
  };
  const normalize = (text) => text.normalize("NFKD").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const people = Array.from(byId("portrait-grid").querySelectorAll(".member-card"), (card) => {
    const name = card.querySelector(".card-name").textContent;
    const person = { ...card.dataset, name, card, photo: card.getAttribute("href") };
    person.searchText = [name, person.alias, person.mount, person.species, person.companion, person.credit]
      .filter(Boolean).map(normalize);
    return person;
  });
  const peopleBySlug = new Map(people.map((person) => [person.slug, person]));
  const filterButtons = Array.from(document.querySelectorAll("[data-filter]"));
  const search = byId("member-search");
  let section = "all";
  let matches = people;

  function applyFilters() {
    const term = normalize(search.value.trim());
    matches = people.filter((person) => {
      const visible = (section === "all" || person.section === section)
        && person.searchText.some((value) => value.includes(term));
      person.card.hidden = !visible;
      return visible;
    });
    for (const button of filterButtons) {
      button.setAttribute("aria-pressed", String(button.dataset.filter === section));
    }
    byId("results").textContent = matches.length + (matches.length === 1 ? " portrait" : " portraits");
    byId("empty-state").hidden = matches.length > 0;
  }

  byId("search-form").hidden = false;
  byId("filters").hidden = false;
  byId("search-form").addEventListener("submit", (event) => event.preventDefault());
  search.addEventListener("input", applyFilters);
  for (const button of filterButtons) {
    button.addEventListener("click", () => {
      section = button.dataset.filter;
      applyFilters();
    });
  }
  byId("reset-search").addEventListener("click", () => {
    section = "all";
    search.value = "";
    applyFilters();
    search.focus();
  });

  const viewer = byId("viewer");
  if (typeof viewer.showModal !== "function") return;

  const areaButtons = Array.from(document.querySelectorAll("[data-area]"));
  const originalTitle = document.title;
  let opener = null;
  let activePerson = null;
  let sequence = [];
  let viewing = "";
  let lastPerson = null;

  function addFact(label, value) {
    const row = document.createElement("div");
    const term = document.createElement("dt");
    const detail = document.createElement("dd");
    term.textContent = label;
    detail.textContent = value;
    row.append(term, detail);
    byId("detail-facts").append(row);
  }

  function showPortrait(person) {
    activePerson = person;
    lastPerson = person;
    sequence = matches.includes(person) ? matches : people;
    const index = sequence.indexOf(person);
    byId("portrait-panel").hidden = false;
    byId("plan-panel").hidden = true;
    byId("viewer-kicker").textContent = "Guild portrait";
    byId("viewer-title").textContent = person.name + " · Guild portrait";
    byId("detail-name").textContent = person.name;
    byId("detail-location").textContent = sectionNames[person.section];
    const photo = byId("detail-photo");
    photo.alt = person.companion ? person.name + " watching the race with a mallard duck." : "Race-day portrait of " + person.name + ".";
    photo.src = person.photo;
    byId("detail-avatar").src = person.avatar;
    byId("detail-avatar").alt = "Original game avatar for " + (person.alias || person.name);
    byId("profile-name").textContent = person.alias || person.name;
    byId("detail-facts").replaceChildren();
    if (person.section === "riders") {
      addFact("Mount", person.mount);
      addFact("Species", person.species);
      addFact("Track position", person.lane + " of 4 from the left");
    } else {
      addFact("Row", person.row === "1" ? "1 · Front row" : person.row);
      addFact("Seat", person.seat);
    }
    if (person.companion) addFact("Companion", person.companion);
    if (person.credit) addFact("Story credit", person.credit);
    byId("open-original").href = person.photo;
    byId("portrait-index").textContent = (index + 1) + " of " + sequence.length;
    byId("previous-person").disabled = sequence.length <= 1;
    byId("next-person").disabled = sequence.length <= 1;
    document.title = person.name + " · At the Finish Line";
  }

  function describePosition(person) {
    if (person.section === "riders") return person.name + " · " + person.mount + " · Position " + person.lane;
    return person.name + " · " + sectionNames[person.section] + " · Row " + person.row + " · Seat " + person.seat;
  }

  function showPlan(area, selected) {
    activePerson = null;
    byId("portrait-panel").hidden = true;
    byId("plan-panel").hidden = false;
    byId("viewer-kicker").textContent = "The finish line";
    byId("viewer-title").textContent = sectionNames[area] + " · Seating plan";
    document.title = sectionNames[area] + " · Seating plan";
    for (const button of areaButtons) {
      button.setAttribute("aria-pressed", String(button.dataset.area === area));
    }
    const crop = crops[area];
    const image = byId("map-image");
    image.src = areaButtons.find((button) => button.dataset.area === area).dataset.image;
    image.alt = area === "riders" ? "The four riders at the finish line." : sectionNames[area] + " in the finish-line photograph.";
    image.width = crop.width;
    image.height = crop.height;
    const markers = document.createDocumentFragment();
    for (const person of people.filter((member) => member.section === area)) {
      const button = document.createElement("button");
      const label = describePosition(person);
      button.type = "button";
      button.className = "map-marker" + (person === selected ? " selected" : "");
      button.dataset.personLink = person.slug;
      button.setAttribute("aria-label", label);
      button.title = label;
      button.textContent = person.lane || (person.row + "·" + person.seat);
      const x = (Number(person.x) * sceneSize.width / 100 - crop.x) / crop.width * 100;
      // Place the marker just below the face so the person stays recognizable.
      const y = (Number(person.y) * sceneSize.height / 100 + (person.lane ? 57 : 24) - crop.y) / crop.height * 100;
      button.style.left = x + "%";
      button.style.top = y + "%";
      markers.append(button);
    }
    byId("map-markers").replaceChildren(markers);
    const legend = area === "riders" ? "Riders are numbered from left to right in the picture." : "Each marker shows row · seat. Seats are numbered from left to right in the picture.";
    byId("map-caption").textContent = selected ? describePosition(selected) + "." : legend;
  }

  function renderRoute() {
    const [kind, value, selectedSlug] = location.hash.slice(1).split("/");
    const isPortrait = kind === "portrait" && peopleBySlug.has(value);
    if (!isPortrait && kind !== "plan") {
      if (viewer.open) {
        viewer.close();
        document.documentElement.classList.remove("guide-viewer-open");
        const target = opener?.isConnected && !opener.hidden ? opener : lastPerson?.card;
        if (target && !target.hidden) target.focus({ preventScroll: Boolean(opener) });
      }
      opener = null;
      viewing = "";
      activePerson = null;
      document.title = originalTitle;
      return;
    }
    const previousView = viewing;
    const wasOpen = viewer.open;
    viewing = isPortrait ? "portrait" : "plan";
    if (isPortrait) {
      showPortrait(peopleBySlug.get(value));
    } else {
      const area = Object.hasOwn(crops, value) ? value : "left";
      const selected = peopleBySlug.get(selectedSlug);
      showPlan(area, selected?.section === area ? selected : null);
    }
    if (!wasOpen) {
      viewer.showModal();
      document.documentElement.classList.add("guide-viewer-open");
    }
    if (!wasOpen || previousView !== viewing) {
      const target = viewing === "plan" ? viewer.querySelector(".map-marker.selected") : null;
      (target || byId("close-viewer")).focus({ preventScroll: true });
    }
    viewer.scrollTop = 0;
  }

  function visit(hash, trigger) {
    if (!viewer.open) {
      opener = trigger || document.activeElement;
      history.pushState({ ...history.state, guildSeatingViewer: true }, "", hash);
    } else {
      history.replaceState(history.state, "", hash);
    }
    renderRoute();
  }

  function closeViewer() {
    if (history.state?.guildSeatingViewer) {
      history.back();
    } else {
      history.replaceState(history.state, "", "#portraits");
      renderRoute();
    }
  }

  function step(delta) {
    if (!activePerson || sequence.length < 2) return;
    const index = (sequence.indexOf(activePerson) + delta + sequence.length) % sequence.length;
    visit("#portrait/" + sequence[index].slug);
  }

  for (const person of people) {
    person.card.setAttribute("href", "#portrait/" + person.slug);
    person.card.dataset.personLink = person.slug;
  }
  for (const anchor of document.querySelectorAll("a[data-person-link]")) {
    anchor.setAttribute("href", "#portrait/" + anchor.dataset.personLink);
  }
  for (const anchor of document.querySelectorAll("[data-plan-link]")) anchor.hidden = false;
  document.addEventListener("click", (event) => {
    const trigger = event.target.closest('[data-person-link], [data-plan-link], a[href="#story"]');
    if (!trigger || event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
    if (trigger.hash === "#story") {
      byId("story").open = true;
      return;
    }
    event.preventDefault();
    const hash = trigger.hasAttribute("data-plan-link") ? "#plan" : "#portrait/" + trigger.dataset.personLink;
    visit(hash, trigger);
  });
  for (const button of areaButtons) {
    button.addEventListener("click", () => visit("#plan/" + button.dataset.area));
  }
  byId("locate-seat").addEventListener("click", () => {
    if (activePerson) visit("#plan/" + activePerson.section + "/" + activePerson.slug);
  });
  byId("close-viewer").addEventListener("click", closeViewer);
  byId("previous-person").addEventListener("click", () => step(-1));
  byId("next-person").addEventListener("click", () => step(1));
  viewer.addEventListener("cancel", (event) => { event.preventDefault(); closeViewer(); });
  viewer.addEventListener("click", (event) => {
    if (event.target !== viewer) return;
    const bounds = viewer.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) closeViewer();
  });
  viewer.addEventListener("keydown", (event) => {
    if (!activePerson || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      step(event.key === "ArrowLeft" ? -1 : 1);
    }
  });
  window.addEventListener("hashchange", renderRoute);
  renderRoute();
})();
