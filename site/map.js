/* Price per marla map.
 *
 * Reads data/cities.json and data/<city>.json (written by `python -m zameen map`).
 * Two layers:
 *   Named areas - one circle per Zameen location at its centre (Zameen publishes
 *                 points, not boundaries). Colour = median price per marla,
 *                 size = number of listings. Hollow = under 5 listings.
 *   Grid        - ~0.74 km2 hexagons, median of the listings inside each.
 * State lives in the URL hash so any view can be shared.
 */
(() => {
  "use strict";

  // 5-step single-hue ramps (validated: monotone lightness, visible gaps,
  // lightest step clears 2:1 on its surface). Dark mode flips the anchor so
  // the most expensive class is always the highest-contrast one.
  const RAMP = {
    light: ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281"],
    dark: ["#184f95", "#256abf", "#3987e5", "#6da7ec", "#b7d3f6"],
  };
  const SURFACE = { light: "#fcfcfb", dark: "#1a1a19" };
  // Esri's gray canvas basemaps: muted, keyless, with labels on a separate
  // layer so place names can sit ABOVE the price marks.
  const TILES = {
    light: ["World_Light_Gray_Base", "World_Light_Gray_Reference"],
    dark: ["World_Dark_Gray_Base", "World_Dark_Gray_Reference"],
  };
  const UNIT = { marla: { div: 1, label: "marla" }, sqft: { div: 225, label: "sq ft" }, sqyd: { div: 25, label: "sq yd" } };
  const DETAIL_NAMES = { 3: "main areas", 4: "sub-areas", 5: "societies" };
  const MIN_N = 5;

  const $ = (id) => document.getElementById(id);
  const state = { city: null, cat: "houses", layer: "areas", detail: "auto", unit: "marla", q: "" };
  const cache = {};
  let data = null, map, base, labels, areaLayer, hexLayer, theme = currentTheme();
  const markers = new Map();   // area id -> circle marker

  // ---------- formatting ----------
  function pkr(v) {
    if (v == null) return "–";
    if (v >= 1e7) return `${(v / 1e7).toFixed(v >= 1e8 ? 1 : 2)} crore`;
    if (v >= 1e5) return `${(v / 1e5).toFixed(1)} lakh`;
    // 3 significant figures: these are medians of asking prices, so "72,917"
    // would claim a precision the data doesn't have.
    return `PKR ${(+v.toPrecision(3)).toLocaleString("en-US")}`;
  }
  const perUnit = (ppm) => ppm / UNIT[state.unit].div;
  const fmtUnit = (ppm) => pkr(perUnit(ppm));
  const unitLabel = () => UNIT[state.unit].label;
  const plural = (n, w) => `${n.toLocaleString("en-US")} ${w}${n === 1 ? "" : "s"}`;
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // ---------- theme ----------
  function currentTheme() {
    const t = document.documentElement.dataset.theme;
    if (t === "light" || t === "dark") return t;
    return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  const ramp = () => RAMP[theme];
  function colorFor(ppm) {
    const b = cat().breaks;
    let i = 0;
    while (i < b.length && ppm >= b[i]) i++;
    return ramp()[i];
  }

  // ---------- state <-> URL ----------
  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    for (const k of ["city", "cat", "layer", "detail", "unit"]) if (p.get(k)) state[k] = p.get(k);
  }
  function writeHash() {
    const p = new URLSearchParams({ city: state.city, cat: state.cat, layer: state.layer });
    if (state.detail !== "auto") p.set("detail", state.detail);
    if (state.unit !== "marla") p.set("unit", state.unit);
    history.replaceState(null, "", `#${p}`);
  }

  // ---------- data helpers ----------
  const cat = () => data.categories[state.cat] || Object.values(data.categories)[0];
  function viewLevel() {
    if (state.detail !== "auto") return +state.detail;
    const z = map.getZoom();
    return z <= 12 ? 3 : z === 13 ? 4 : 5;
  }
  /* Areas to draw at level L: every area AT level L, plus coarser areas that
     have no finer children (so places Zameen never subdivides don't vanish
     when you zoom in). */
  function areasAt(L) {
    const areas = cat().areas;
    const hasKids = new Set(areas.map((a) => a.parent));
    return areas.filter((a) => a.lvl === L || (a.lvl < L && !hasKids.has(a.id)));
  }

  // ---------- map ----------
  function initMap() {
    map = L.map("map", { zoomControl: false, preferCanvas: true, minZoom: 9, maxZoom: 17 });
    L.control.zoom({ position: "topright" }).addTo(map);
    map.createPane("labels");
    map.getPane("labels").style.zIndex = 450;            // above marks
    map.getPane("labels").style.pointerEvents = "none";   // never steal hover/clicks
    setTiles();
    map.on("zoomend", () => { if (state.layer === "areas" && state.detail === "auto") drawAreas(); renderList(); });
  }
  function setTiles() {
    if (base) base.remove();
    if (labels) labels.remove();
    const [b, l] = TILES[theme];
    const url = (s) => `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/${s}/MapServer/tile/{z}/{y}/{x}`;
    const attribution = 'Basemap &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors · Listings: Zameen.com';
    const opts = { maxZoom: 19, maxNativeZoom: 16 };
    base = L.tileLayer(url(b), { ...opts, attribution }).addTo(map);
    labels = L.tileLayer(url(l), { ...opts, pane: "labels" }).addTo(map);
  }

  function radius(n) { return 5 + 4 * Math.log10(Math.max(n, 1)); }

  function drawAreas() {
    if (areaLayer) areaLayer.remove();
    if (hexLayer) { hexLayer.remove(); hexLayer = null; }
    markers.clear();
    areaLayer = L.layerGroup();
    const L_ = viewLevel();
    // Big circles first so small ones sit on top and stay clickable.
    const list = areasAt(L_).slice().sort((a, b) => b.n - a.n);
    for (const a of list) {
      const col = colorFor(a.med);
      const m = L.circleMarker([a.lat, a.lng], {
        radius: radius(a.n),
        color: a.low ? col : SURFACE[theme],   // 2px surface ring separates overlapping marks
        weight: a.low ? 1.5 : 2,
        dashArray: a.low ? "3 3" : null,
        fillColor: col,
        fillOpacity: a.low ? 0.15 : 0.9,
      });
      m.bindTooltip(() => tipHtml(a), { className: "tip", direction: "top", offset: [0, -radius(a.n)], opacity: 1 });
      m.bindPopup(() => popupHtml(a), { maxWidth: 300 });
      m.addTo(areaLayer);
      markers.set(a.id, m);
    }
    areaLayer.addTo(map);
  }

  function drawGrid() {
    if (areaLayer) { areaLayer.remove(); areaLayer = null; }
    if (hexLayer) hexLayer.remove();
    markers.clear();
    hexLayer = L.layerGroup();
    for (const h of cat().hexes) {
      const col = colorFor(h.med);
      L.polygon(h.b, { color: SURFACE[theme], weight: 1, fillColor: col, fillOpacity: h.n < MIN_N ? 0.45 : 0.8 })
        .bindTooltip(`<strong>${fmtUnit(h.med)} <span class="muted">/ ${unitLabel()}</span></strong><span class="muted">${plural(h.n, "listing")} in this cell</span>`,
          { className: "tip", sticky: true, opacity: 1 })
        .addTo(hexLayer);
    }
    hexLayer.addTo(map);
  }

  function drawLayer() { state.layer === "grid" ? drawGrid() : drawAreas(); }

  function tipHtml(a) {
    return `<strong>${esc(a.name)}</strong>${fmtUnit(a.med)} <span class="muted">/ ${unitLabel()} · ${plural(a.n, "listing")}</span>`;
  }
  function popupHtml(a) {
    const c = cat();
    const vsCity = a.med / c.city.med;
    const rel = vsCity >= 1.05 ? `${Math.round((vsCity - 1) * 100)}% above` : vsCity <= 0.95 ? `${Math.round((1 - vsCity) * 100)}% below` : "about the same as";
    const kind = state.cat === "houses" ? "house" : "plot";
    return `<div class="pop">
      <h3>${esc(a.name)}</h3>
      ${a.path !== a.name ? `<div class="pop-path">${esc(a.path)}</div>` : `<div class="pop-path">${esc(data.name)}</div>`}
      <div class="pop-big">${fmtUnit(a.med)} <small>/ ${unitLabel()} median</small></div>
      <dl>
        <dt>Middle half of listings</dt><dd>${fmtUnit(a.p25)} – ${fmtUnit(a.p75)}</dd>
        <dt>Mean</dt><dd>${fmtUnit(a.mean)}</dd>
        <dt>vs ${esc(data.name)} median</dt><dd>${rel}</dd>
        <dt>Typical ${kind}</dt><dd>${a.size} marla, ${pkr(a.price)}</dd>
        <dt>Listings</dt><dd>${a.n.toLocaleString("en-US")}</dd>
      </dl>
      ${a.low ? `<p class="warn">Fewer than ${MIN_N} listings: treat as a rough guide.</p>` : ""}
    </div>`;
  }

  // ---------- panel ----------
  function renderHeadline() {
    const c = cat().city;
    $("hero-value").innerHTML = `${fmtUnit(c.med)} <small>/ ${unitLabel()}</small>`;
    $("hero-sub").textContent =
      `City median for ${cat().label.toLowerCase()}. Middle half of listings: ${fmtUnit(c.p25)} to ${fmtUnit(c.p75)}. Based on ${plural(c.n, "listing")}.`;
    $("snapshot-date").textContent = new Date(data.scraped_at).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  }

  function renderLegend() {
    const b = cat().breaks, r = ramp();
    $("legend-scale").innerHTML = r.map((c) => `<span style="background:${c}"></span>`).join("");
    // Compact legend numbers: 3,600,000 -> "36L", 16,000 -> "16k". Breaks are
    // already rounded to 2 significant figures, so nothing is lost.
    const short = (ppm) => {
      const v = perUnit(ppm);
      const trim = (x) => String(+x.toPrecision(2));
      if (v >= 1e7) return `${trim(v / 1e7)} cr`;
      if (v >= 1e5) return `${trim(v / 1e5)}L`;
      if (v >= 1e3) return `${trim(v / 1e3)}k`;
      return trim(v);
    };
    const labels = [`< ${short(b[0])}`, ...b.slice(0, -1).map((v, i) => `${short(v)}–${short(b[i + 1])}`), `${short(b[b.length - 1])}+`];
    $("legend-labels").innerHTML = labels.map((t) => `<span>${t}</span>`).join("");
    $("legend-note").textContent = state.layer === "grid"
      ? `Each colour holds a fifth of ${data.name}'s listings. Cells need at least 3 listings; paler cells have under ${MIN_N}.`
      : `Each colour holds a fifth of ${data.name}'s listings. L = lakh, k = thousand. Circle size = number of listings.`;
  }

  function renderList() {
    const ol = $("area-list");
    const q = state.q.trim().toLowerCase();
    let items, title;
    if (q) {
      items = cat().areas.filter((a) => a.path.toLowerCase().includes(q));
      title = `${items.length.toLocaleString("en-US")} ${items.length === 1 ? "match" : "matches"}`;
    } else {
      const L_ = state.layer === "grid" ? 3 : viewLevel();
      items = areasAt(L_).filter((a) => !a.low);
      title = `${items.length} ${DETAIL_NAMES[L_]}, priciest first`;
    }
    items = items.slice().sort((a, b) => b.med - a.med).slice(0, 400);
    $("list-title").textContent = title;
    if (!items.length) { ol.innerHTML = `<li class="empty">No areas match.</li>`; return; }
    ol.innerHTML = items.map((a) => {
      const col = colorFor(a.med);
      const parent = a.path.includes(" > ") ? a.path.slice(0, a.path.lastIndexOf(" > ")) : "";
      return `<li><button data-id="${esc(a.id)}">
        <span class="dot${a.low ? " low" : ""}" style="background:${col};border-color:${col}"></span>
        <span class="name">${esc(a.name)}${parent ? `<span class="path">${esc(parent)}</span>` : ""}</span>
        <span class="val">${fmtUnit(a.med)}<small>${plural(a.n, "listing")}</small></span>
      </button></li>`;
    }).join("");
  }

  function focusArea(id) {
    const a = cat().areas.find((x) => x.id === id);
    if (!a) return;
    if (state.layer !== "areas") setLayer("areas");
    // Jump to the zoom where this area's level is drawn. No animation: the
    // zoomend redraw then happens synchronously, BEFORE we open the popup
    // (an animated zoom redrew afterwards and closed it).
    const z = state.detail === "auto"
      ? (a.lvl <= 3 ? 12 : a.lvl === 4 ? 13 : 14)
      : Math.max(map.getZoom(), 13);
    // Centre the area in the part of the map the panel doesn't cover.
    const shift = isPhone() ? 0 : 196;   // half the desktop panel's width
    const target = map.unproject(map.project([a.lat, a.lng], z).subtract([shift, 0]), z);
    map.setView(target, z, { animate: false });
    drawAreas();
    const m = markers.get(id);
    if (m) m.openPopup();
    else L.popup().setLatLng([a.lat, a.lng]).setContent(popupHtml(a)).openOn(map);
    if (isPhone()) setCollapsed(true);
  }

  // ---------- controls ----------
  function setSeg(groupId, attr, value) {
    for (const b of $(groupId).querySelectorAll("button")) b.setAttribute("aria-checked", String(b.dataset[attr] === value));
  }
  function setLayer(layer) {
    state.layer = layer;
    setSeg("layer-seg", "layer", layer);
    $("detail-control").classList.toggle("hidden", layer === "grid");
    drawLayer(); renderLegend(); renderList(); writeHash();
  }
  function renderAll() {
    setSeg("cat-seg", "cat", state.cat);
    setSeg("layer-seg", "layer", state.layer);
    setSeg("detail-seg", "detail", state.detail);
    $("detail-control").classList.toggle("hidden", state.layer === "grid");
    $("unit").value = state.unit;
    renderHeadline(); renderLegend(); drawLayer(); renderList(); writeHash();
  }
  function setCollapsed(c) {
    $("panel").classList.toggle("collapsed", c);
    $("sheet-toggle").setAttribute("aria-expanded", String(!c));
  }
  function wireSeg(groupId, attr, fn) {
    $(groupId).addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (b) fn(b.dataset[attr]);
    });
    // Arrow keys move between options, as a radiogroup should.
    $(groupId).addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
      const bs = [...$(groupId).querySelectorAll("button")];
      const i = bs.findIndex((b) => b.getAttribute("aria-checked") === "true");
      const n = bs[(i + (e.key === "ArrowRight" ? 1 : bs.length - 1)) % bs.length];
      n.focus(); fn(n.dataset[attr]);
    });
  }

  async function loadCity(key, fit = true) {
    if (!cache[key]) {
      const r = await fetch(`data/${key}.json`, { cache: "no-cache" });   // revalidate: data changes after each scrape
      if (!r.ok) throw new Error(`could not load data for ${key}`);
      cache[key] = await r.json();
    }
    data = cache[key];
    state.city = key;
    $("city").value = key;
    if (!data.categories[state.cat]) state.cat = Object.keys(data.categories)[0];
    if (fit) {
      const phone = isPhone();
      // Leave room for the panel: on the left on desktop, below on phones (bottom sheet).
      map.fitBounds(data.bounds, {
        paddingTopLeft: phone ? [10, 10] : [392, 20],
        paddingBottomRight: phone ? [10, $("panel").offsetHeight + 10] : [20, 20],
      });
    }
    renderAll();
  }
  const isPhone = () => matchMedia("(max-width: 760px)").matches;

  async function init() {
    readHash();
    // Phones: start with the sheet collapsed to its header so the map is visible.
    if (isPhone()) setCollapsed(true);
    initMap();
    const cities = await (await fetch("data/cities.json", { cache: "no-cache" })).json();
    $("city").innerHTML = cities.map((c) => `<option value="${c.key}">${esc(c.name)}</option>`).join("");
    if (!cities.some((c) => c.key === state.city)) state.city = cities[0].key;

    $("city").addEventListener("change", (e) => loadCity(e.target.value));
    wireSeg("cat-seg", "cat", (v) => { state.cat = v; renderAll(); });
    wireSeg("layer-seg", "layer", setLayer);
    wireSeg("detail-seg", "detail", (v) => { state.detail = v; setSeg("detail-seg", "detail", v); drawAreas(); renderList(); writeHash(); });
    $("unit").addEventListener("change", (e) => { state.unit = e.target.value; renderAll(); });
    $("search").addEventListener("input", (e) => { state.q = e.target.value; renderList(); });
    $("area-list").addEventListener("click", (e) => { const b = e.target.closest("button[data-id]"); if (b) focusArea(b.dataset.id); });
    $("sheet-toggle").addEventListener("click", () => setCollapsed(!$("panel").classList.contains("collapsed")));
    // Re-theme when the OS setting changes or a host page sets data-theme.
    const retheme = () => { const t = currentTheme(); if (t !== theme) { theme = t; setTiles(); renderAll(); } };
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", retheme);
    new MutationObserver(retheme).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    // A pasted or edited link (#city=...&cat=...) switches the view in place.
    window.addEventListener("hashchange", () => {
      const prev = state.city;
      readHash();
      if (state.city !== prev) loadCity(state.city); else renderAll();
    });

    await loadCity(state.city);
  }

  init().catch((err) => {
    console.error(err);
    $("hero-value").textContent = "Couldn't load the data";
    $("hero-sub").textContent = "Serve this folder over HTTP (python3 -m http.server) rather than opening the file directly.";
  });
})();
