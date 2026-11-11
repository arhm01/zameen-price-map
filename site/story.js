/* What a Marla Costs: write-up page.
 * Every number and chart is drawn from data/insights.json (python -m zameen map),
 * so the text can't drift from the data. Charts: Observable Plot.
 */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const TYPES = ["houses", "plots"];
  const TYPE_LABEL = { houses: "Houses", plots: "Plots" };
  let D = null;

  // ---------- formatting ----------
  const lakh = (v) => v / 1e5;
  const fL = (v, d = 1) => `${lakh(v).toFixed(d)} lakh`;
  const fNum = (v) => Math.round(v).toLocaleString("en-US");
  const fPct = (v) => `${Math.round(v * 100)}%`;
  function pkr(v) {
    if (v >= 1e7) return `${(v / 1e7).toFixed(v >= 1e8 ? 1 : 2)} crore`;
    if (v >= 1e5) return `${(v / 1e5).toFixed(0)} lakh`;
    return `PKR ${fNum(v)}`;
  }
  const times = (r) => `${r >= 10 ? Math.round(r) : r.toFixed(1)}x`;
  const cityName = (k) => (D.cities.find((c) => c.city === k) || {}).name || k;
  const width = (el) => Math.max(280, el.clientWidth);
  const colors = () => ({ houses: css("--s1"), plots: css("--s2") });

  function plotStyle() {
    return { background: "transparent", color: css("--ink-2"), fontSize: "12px", overflow: "visible",
             fontFamily: "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif" };
  }
  function mount(id, chart) {
    const el = $(id);
    el.replaceChildren(chart);
  }

  // ---------- headline numbers ----------
  function fillTokens() {
    const t = D.totals;
    const vals = {
      scraped: fNum(t.scraped), used: fNum(t.used), hoods: fNum(D.hoods.length), cities: String(t.cities),
      coverage: `${((t.scraped / t.on_zameen) * 100).toFixed(2)}%`, requests: fNum(t.requests),
      minutes: `${Math.round(t.seconds / 60)} min`,
      date: new Date(D.snapshot_date).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }),
    };
    for (const el of document.querySelectorAll("[data-t]")) el.textContent = vals[el.dataset.t] ?? "";
  }

  // ---------- 1. cities ----------
  function citiesChart() {
    const rows = [];
    for (const c of D.cities) for (const t of TYPES) rows.push({ city: c.name, type: t, ...c[t] });
    const order = D.cities.slice().sort((a, b) => b.houses.med - a.houses.med).map((c) => c.name);
    const col = colors();
    const off = { houses: -7, plots: 7 };
    const el = $("chart-cities");
    const marks = [];
    for (const t of TYPES) {
      const d = rows.filter((r) => r.type === t);
      marks.push(
        Plot.ruleY(d, { y: "city", x1: (r) => lakh(r.p25), x2: (r) => lakh(r.p75), stroke: col[t], strokeWidth: 6,
                        strokeOpacity: 0.3, strokeLinecap: "round", dy: off[t] }),
        Plot.dot(d, { y: "city", x: (r) => lakh(r.med), fill: col[t], r: 6, stroke: css("--surface"), strokeWidth: 2, dy: off[t] }),
        Plot.text(d, { y: "city", x: (r) => lakh(r.p75), text: (r) => lakh(r.med).toFixed(1), dx: 10, dy: off[t],
                       textAnchor: "start", fill: css("--ink"), fontWeight: 600 }),
      );
    }
    marks.push(Plot.tip(rows, Plot.pointer({
      y: "city", x: (r) => lakh(r.med), dy: (r) => off[r.type],
      title: (r) => `${r.city}, ${TYPE_LABEL[r.type].toLowerCase()}\nMedian ${fL(r.med)} / marla\nMiddle half ${fL(r.p25)} to ${fL(r.p75)}\n${fNum(r.used)} listings`,
    })));
    mount("chart-cities", Plot.plot({
      width: width(el), height: 280, marginLeft: 84, marginRight: 40, style: plotStyle(),
      x: { label: "PKR lakh per marla →", grid: true, domain: [0, Math.max(...rows.map((r) => lakh(r.p75))) * 1.08] },
      y: { label: null, domain: order, padding: 0.3 },
      marks,
    }));

    const by = (t) => D.cities.slice().sort((a, b) => b[t].med - a[t].med);
    const ratios = D.cities.map((c) => c.houses.med / c.plots.med);
    $("cities-answer").innerHTML =
      `Median house: ${by("houses").map((c) => `<strong>${c.name}</strong> ${fL(c.houses.med)}`).join(", ")} a marla. ` +
      `Median plot: ${by("plots").map((c) => `${c.name} ${fL(c.plots.med)}`).join(", ")}. ` +
      `In every city a house asks <strong>${Math.min(...ratios).toFixed(1)} to ${Math.max(...ratios).toFixed(1)} times</strong> ` +
      `as much per marla as a plot. That gap is the building.`;
  }

  // ---------- 2. distance ----------
  function distanceChart() {
    const cities = ["islamabad", "karachi", "lahore"].filter((c) => D.gradient.some((g) => g.city === c));
    const data = D.gradient.filter((g) => cities.includes(g.city)).map((g) => ({ ...g, name: cityName(g.city), v: lakh(g.med) }));
    const col = colors();
    const el = $("chart-distance");
    const narrow = width(el) < 640;
    const facet = narrow ? { fy: "name" } : { fx: "name" };
    mount("chart-distance", Plot.plot({
      width: width(el), height: narrow ? 620 : 320, marginLeft: 48, marginBottom: 40, marginRight: narrow ? 74 : 20,
      style: plotStyle(),
      x: { label: "km from centre →", domain: [0, 42], ticks: [0, 10, 20, 30, 40] },
      y: { label: "↑ lakh per marla", grid: true },
      color: { domain: TYPES, range: [col.houses, col.plots] },
      fx: { label: null, domain: cities.map(cityName) }, fy: { label: null, domain: cities.map(cityName) },
      marks: [
        Plot.line(data, { x: "mid", y: "v", stroke: "type", strokeWidth: 2, curve: "monotone-x", ...facet }),
        Plot.dot(data, { x: "mid", y: "v", fill: "type", r: 4, stroke: css("--surface"), strokeWidth: 1.5, ...facet }),
        Plot.tip(data, Plot.pointer({ x: "mid", y: "v", ...facet,
          title: (g) => `${g.name}, ${g.type}, ${g.from}–${g.to} km\nMedian ${fL(g.med)} / marla\n${fNum(g.n)} listings` })),
      ],
    }));

    const drop = (city, t) => {
      const s = D.gradient.filter((g) => g.city === city && g.type === t).sort((a, b) => a.from - b.from);
      return s.length > 1 ? { first: s[0], last: s[s.length - 1], r: s[0].med / s[s.length - 1].med } : null;
    };
    const ip = drop("islamabad", "plots"), ih = drop("islamabad", "houses");
    const lp = drop("lahore", "plots"), lh = drop("lahore", "houses");
    const kp = drop("karachi", "plots"), kh = drop("karachi", "houses");
    $("centre-list").textContent = cities.map((c) => `${cityName(c)}: ${D.centres[c]}`).join(", ");
    if (ip && ih) {
      $("distance-answer").innerHTML =
        `Within ${ip.first.to} km of ${D.centres.islamabad}, an Islamabad plot asks <strong>${fL(ip.first.med, 0)}</strong> a marla. ` +
        `${ip.last.from}+ km out it asks ${fL(ip.last.med)}: a <strong>${times(ip.r)} drop</strong>. Houses fall only ${times(ih.r)} over the same distance. ` +
        `Near the centre a house asks about what bare land does, so the land is nearly the whole price. On the edge, the building is most of it. ` +
        `Karachi (plots ${times(kp.r)}, houses ${times(kh.r)}) and Lahore (plots ${times(lp.r)}, houses ${times(lh.r)}) show the same pattern, less steeply.`;
    }
    $("distance-note").textContent = "Faisalabad is left out: its listings show no clear distance pattern, because prices there follow individual societies more than distance from the centre.";
  }

  // ---------- 3. size ----------
  function sizeChart() {
    const rows = [];
    for (const t of TYPES) {
      const s = D.size[t];
      if (!s) continue;
      rows.push({ type: t, size: "5 marla", v: 100, areas: null });
      rows.push({ type: t, size: "10 marla", v: s.r10.ratio * 100, areas: s.r10.areas });
      rows.push({ type: t, size: "1 kanal", v: s.r20.ratio * 100, areas: s.r20.areas });
    }
    const col = colors();
    const el = $("chart-size");
    mount("chart-size", Plot.plot({
      width: width(el), height: 260, marginLeft: 40, style: plotStyle(),
      fx: { label: null, domain: ["5 marla", "10 marla", "1 kanal"], padding: 0.15 },
      x: { axis: null, domain: TYPES, padding: 0.12 },
      y: { label: "↑ index (5 marla = 100)", domain: [0, 110], grid: true, ticks: [0, 25, 50, 75, 100] },
      color: { domain: TYPES, range: [col.houses, col.plots] },
      marks: [
        Plot.barY(rows, { fx: "size", x: "type", y: "v", fill: "type", rx: 4 }),
        Plot.text(rows, { fx: "size", x: "type", y: "v", text: (r) => Math.round(r.v), dy: -8, fill: css("--ink"), fontWeight: 600 }),
        Plot.tip(rows, Plot.pointer({ fx: "size", x: "type", y: "v",
          title: (r) => r.areas ? `${TYPE_LABEL[r.type]} at ${r.size}: ${Math.round(r.v)}\n(median of ${r.areas} neighbourhoods)` : `${TYPE_LABEL[r.type]} at 5 marla: the baseline` })),
      ],
    }));
    const p = D.size.plots, h = D.size.houses;
    $("size-answer").innerHTML =
      `Inside the same neighbourhood, a <strong>1-kanal plot asks ${fPct(1 - p.r20.ratio)} less per marla</strong> than a 5-marla plot ` +
      `(median of ${p.r20.areas} neighbourhoods), and a 10-marla plot ${fPct(1 - p.r10.ratio)} less. ` +
      `Houses show the same discount: ${fPct(1 - h.r20.ratio)} less per marla at 1 kanal (${h.r20.areas} neighbourhoods).`;
  }

  // ---------- 4. brands ----------
  function brandsChart() {
    const rows = {};
    for (const b of D.brands) {
      const key = `${b.brand} · ${cityName(b.city)}`;
      rows[key] = rows[key] || { key, brand: b.brand, city: b.city };
      rows[key][b.type] = b;
    }
    const list = Object.values(rows).filter((r) => r.houses && r.plots)
      .sort((a, b) => (a.brand === b.brand ? b.plots.med - a.plots.med : a.brand.localeCompare(b.brand)));
    const label = (r) => `${r.key} · ${Math.round(r.plots.km)} km out`;
    const col = colors();
    const el = $("chart-brands");
    const pts = list.flatMap((r) => TYPES.map((t) => ({ label: label(r), type: t, v: lakh(r[t].med), b: r[t], city: r.city })));
    mount("chart-brands", Plot.plot({
      width: width(el), height: 60 + list.length * 40, marginLeft: width(el) < 520 ? 150 : 210, marginRight: 30, style: plotStyle(),
      x: { label: "PKR lakh per marla →", grid: true, domain: [0, Math.max(...pts.map((p) => p.v)) * 1.1] },
      y: { label: null, domain: list.map(label) },
      color: { domain: TYPES, range: [col.houses, col.plots] },
      marks: [
        Plot.ruleY(list, { y: label, x1: (r) => lakh(r.plots.med), x2: (r) => lakh(r.houses.med), stroke: css("--axis"), strokeWidth: 2 }),
        Plot.dot(pts, { y: "label", x: "v", fill: "type", r: 6, stroke: css("--surface"), strokeWidth: 2 }),
        Plot.text(pts, { y: "label", x: "v", text: (p) => p.v.toFixed(p.v < 10 ? 1 : 0), dy: -13, fill: css("--ink-2"), fontSize: 11 }),
        Plot.tip(pts, Plot.pointer({ y: "label", x: "v",
          title: (p) => `${p.b.area}, ${cityName(p.city)} ${p.type}\nMedian ${fL(p.b.med)} / marla\nListings ${fNum(p.b.n)}, median ${p.b.km} km from ${D.centres[p.city]}` })),
      ],
    }));
    const dha = list.filter((r) => r.brand === "DHA");
    const bah = list.filter((r) => r.brand !== "DHA");
    const hi = dha[0], lo = dha[dha.length - 1];
    $("brands-answer").innerHTML =
      `DHA plots ask ${dha.map((r) => `${fL(r.plots.med)} in ${cityName(r.city)}`).join(", ")} a marla, ` +
      `<strong>${times(hi.plots.med / lo.plots.med)} apart</strong>. Bahria Town plots range from ` +
      `${fL(bah[0].plots.med)} (${cityName(bah[0].city)}) to ${fL(bah[bah.length - 1].plots.med)} (${cityName(bah[bah.length - 1].city)}). ` +
      `The brand doesn't set the price. <strong>Distance does</strong>: DHA Karachi is a coastal neighbourhood ${Math.round(hi.plots.km)} km from Saddar, ` +
      `DHA Islamabad sits ${Math.round(lo.plots.km)} km out on the GT Road, and Bahria Town Karachi is ${Math.round(bah[bah.length - 1].plots.km)} km out on the M-9. ` +
      `Within each brand, price falls in exactly the order distance rises.`;
  }

  // ---------- 5. spread (interactive) ----------
  const spreadState = { city: "lahore", type: "houses" };
  function spreadChart() {
    const { city, type } = spreadState;
    const hoods = D.hoods.filter((h) => h.city === city && h.type === type && h.n >= 20).sort((a, b) => b.med - a.med);
    const s = D.spread.find((x) => x.city === city && x.type === type);
    const el = $("chart-spread");
    if (hoods.length < 4) { el.textContent = "Not enough neighbourhoods with 20+ listings."; return; }
    const k = Math.min(10, Math.floor(hoods.length / 2));
    const show = [...hoods.slice(0, k), { gap: true, name: "· · ·" }, ...hoods.slice(-k)];
    const lab = (h) => h.gap ? h.name : (h.parent ? `${h.name} (${h.parent})` : h.name);
    const domain = show.map(lab);
    const narrow = width(el) < 560;
    const data = show.filter((h) => !h.gap).map((h, i) => ({ ...h, label: lab(h), v: lakh(h.med), top: i < k }));
    $("spread-title").textContent = `The ${k} priciest and ${k} cheapest ${type === "houses" ? "house" : "plot"} neighbourhoods in ${cityName(city)}`;
    $("spread-sub").textContent = `Median asking price per marla, neighbourhoods with 20+ listings (${hoods.length} qualify). ` +
      (s ? `Priciest tenth vs cheapest tenth: ${s.ratio.toFixed(1)}x.` : "");
    mount("chart-spread", Plot.plot({
      width: width(el), height: 40 + domain.length * 24, marginLeft: narrow ? 170 : 290, marginRight: 50, style: plotStyle(),
      x: { label: "PKR lakh per marla →", grid: true, axis: "top" },
      // Long names are shortened on the axis; the tooltip shows them in full.
      y: { label: null, domain, tickFormat: (t) => { const max = narrow ? 24 : 40; return t.length > max ? t.slice(0, max - 1) + "…" : t; } },
      marks: [
        Plot.barX(data, { y: "label", x: "v", fill: (d) => (d.top ? css("--bar") : css("--bar-2")), rx: 3, insetTop: 3, insetBottom: 3 }),
        Plot.text(data, { y: "label", x: "v", text: (d) => d.v.toFixed(d.v < 10 ? 1 : 0), dx: 6, textAnchor: "start", fill: css("--ink-2") }),
        Plot.tip(data, Plot.pointerY({ y: "label", x: "v",
          title: (d) => `${d.label}\nMedian ${fL(d.med)} / marla\n${fNum(d.n)} listings` })),
      ],
    }));
  }
  function spreadText() {
    const get = (c, t) => D.spread.find((x) => x.city === c && x.type === t);
    const kp = get("karachi", "plots"), ip = get("islamabad", "plots"), lp = get("lahore", "plots");
    const kh = get("karachi", "houses"), ih = get("islamabad", "houses"), lh = get("lahore", "houses");
    if (!(kp && ip && lp && kh && ih && lh)) return;
    $("spread-answer").innerHTML =
      `In Karachi, the priciest tenth of plot neighbourhoods asks <strong>${kp.ratio.toFixed(1)}x</strong> what the cheapest tenth does. ` +
      `In Islamabad it's ${ip.ratio.toFixed(1)}x, in Lahore ${lp.ratio.toFixed(1)}x. Houses vary far less: ${kh.ratio.toFixed(1)}x in Karachi, ` +
      `${ih.ratio.toFixed(1)}x in Islamabad and just <strong>${lh.ratio.toFixed(1)}x in Lahore</strong>. It's the same lesson again: ` +
      `the building evens prices out, and the land carries the location.`;
  }

  // ---------- 6. budget (interactive) ----------
  const budgetState = { v: 560, type: "houses", size: "10" };
  const MIN_B = 25e5, MAX_B = 25e7;   // 25 lakh to 25 crore, log scale
  function budgetValue(v) {
    const raw = MIN_B * Math.pow(MAX_B / MIN_B, v / 1000);
    const mag = Math.pow(10, Math.floor(Math.log10(raw)) - 1);
    return Math.round(raw / mag) * mag;   // 2 significant figures: 3.3 crore, 85 lakh
  }
  function budgetRender() {
    const B = budgetValue(budgetState.v);
    $("budget-value").textContent = pkr(B);
    const { type, size } = budgetState;
    const cand = D.hoods.filter((h) => h.type === type && h.sizes[size]);
    const fits = cand.filter((h) => h.sizes[size].price <= B);
    const cities = D.cities.map((c) => c.city);
    $("budget-cities").innerHTML = cities.map((c) => {
      const all = cand.filter((h) => h.city === c).length;
      const ok = fits.filter((h) => h.city === c).length;
      const share = all ? ok / all : 0;
      return `<div class="bc"><div class="k">${cityName(c)}</div><div class="v">${ok}<span class="s"> of ${all}</span></div>
        <div class="s">neighbourhoods within budget</div><div class="meter"><i style="width:${(share * 100).toFixed(0)}%"></i></div></div>`;
    }).join("");
    const item = (h) => `<li><span class="nm">${h.name}<span class="pt">${h.parent ? h.parent + ", " : ""}${cityName(h.city)}</span></span>
      <span class="pr">${pkr(h.sizes[size].price)}<small>${h.sizes[size].n} listings</small></span></li>`;
    const top = fits.slice().sort((a, b) => b.sizes[size].price - a.sizes[size].price).slice(0, 8);
    const next = cand.filter((h) => h.sizes[size].price > B).sort((a, b) => a.sizes[size].price - b.sizes[size].price).slice(0, 6);
    $("budget-top").innerHTML = top.length ? top.map(item).join("") : `<li><span class="empty">Nothing at this size fits. Try a bigger budget or a smaller size.</span></li>`;
    $("budget-next").innerHTML = next.length ? next.map(item).join("") : `<li><span class="empty">Everything fits.</span></li>`;
  }

  // ---------- 7. market ----------
  function marketCharts() {
    const el = $("chart-dups");
    const d = D.cities.slice().sort((a, b) => b.dup_share - a.dup_share);
    mount("chart-dups", Plot.plot({
      width: width(el), height: 190, marginLeft: 84, marginRight: 50, style: plotStyle(),
      x: { label: null, axis: null, domain: [0, 0.55] }, y: { label: null, domain: d.map((c) => c.name) },
      marks: [
        Plot.barX(d, { y: "name", x: "dup_share", fill: css("--bar"), rx: 3, insetTop: 6, insetBottom: 6 }),
        Plot.text(d, { y: "name", x: "dup_share", text: (c) => fPct(c.dup_share), dx: 6, textAnchor: "start", fill: css("--ink"), fontWeight: 600 }),
      ],
    }));
    const m = D.cities.slice().sort((a, b) => b.plots_per_house - a.plots_per_house);
    mount("chart-mix", Plot.plot({
      width: width($("chart-mix")), height: 190, marginLeft: 84, marginRight: 50, style: plotStyle(),
      x: { label: null, axis: null, domain: [0, Math.max(...m.map((c) => c.plots_per_house)) * 1.2] },
      y: { label: null, domain: m.map((c) => c.name) },
      marks: [
        Plot.barX(m, { y: "name", x: "plots_per_house", fill: css("--bar"), rx: 3, insetTop: 6, insetBottom: 6 }),
        Plot.ruleX([1], { stroke: css("--axis"), strokeDasharray: "3 3" }),
        Plot.text(m, { y: "name", x: "plots_per_house", text: (c) => c.plots_per_house.toFixed(1), dx: 6, textAnchor: "start", fill: css("--ink"), fontWeight: 600 }),
      ],
    }));
    const agency = D.cities.map((c) => c.agency_share);
    const dups = D.cities.map((c) => c.dup_share);
    const lo = D.cities.find((c) => c.dup_share === Math.min(...dups)), hi = D.cities.find((c) => c.dup_share === Math.max(...dups));
    const r = D.most_repeated;
    const mix = D.cities.slice().sort((a, b) => b.plots_per_house - a.plots_per_house);
    $("market-answer").innerHTML =
      `<strong>${fPct(Math.min(...agency))}–${fPct(Math.max(...agency))} of ads are posted by agencies</strong>, not owners. ` +
      `Between ${fPct(lo.dup_share)} (${lo.name}) and ${fPct(hi.dup_share)} (${hi.name}) of ads exactly repeat another one. ` +
      `The record: one ${r.marla}-marla ${r.type === "houses" ? "house" : "plot"} in ${r.path.split(" > ").slice(-1)[0]}, ${cityName(r.city)}, ` +
      `at ${pkr(r.price)}, <strong>listed ${r.ads} times</strong> by ${r.agencies} ${r.agencies === 1 ? "agency" : "agencies"}. ` +
      `${mix[0].name} has ${mix[0].plots_per_house.toFixed(1)} plot ads for every house ad; ${mix[mix.length - 1].name} about ${mix[mix.length - 1].plots_per_house.toFixed(1)}.`;
  }

  // ---------- controls ----------
  function wireSeg(id, fn) {
    const g = $(id);
    const set = (v) => { for (const b of g.querySelectorAll("button")) b.setAttribute("aria-checked", String(b.dataset.v === v)); fn(v); };
    g.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) set(b.dataset.v); });
    g.addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
      const bs = [...g.querySelectorAll("button")];
      const i = bs.findIndex((b) => b.getAttribute("aria-checked") === "true");
      const n = bs[(i + (e.key === "ArrowRight" ? 1 : bs.length - 1)) % bs.length];
      n.focus(); set(n.dataset.v);
    });
  }

  function renderCharts() {
    citiesChart(); distanceChart(); sizeChart(); brandsChart(); spreadChart(); marketCharts();
  }

  async function init() {
    D = await (await fetch("data/insights.json", { cache: "no-cache" })).json();
    fillTokens();
    $("spread-city").innerHTML = D.cities.filter((c) => D.spread.some((s) => s.city === c.city))
      .map((c) => `<option value="${c.city}"${c.city === spreadState.city ? " selected" : ""}>${c.name}</option>`).join("");
    $("spread-city").addEventListener("change", (e) => { spreadState.city = e.target.value; spreadChart(); });
    wireSeg("spread-type", (v) => { spreadState.type = v; spreadChart(); });
    $("budget").addEventListener("input", (e) => { budgetState.v = +e.target.value; budgetRender(); });
    wireSeg("budget-type", (v) => { budgetState.type = v; budgetRender(); });
    wireSeg("budget-size", (v) => { budgetState.size = v; budgetRender(); });
    spreadText();
    renderCharts();
    budgetRender();

    // Re-draw on resize (charts size to their card) and on theme change (colours come from CSS tokens).
    let w = innerWidth, t;
    addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => { if (innerWidth !== w) { w = innerWidth; renderCharts(); } }, 150); });
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", renderCharts);
    new MutationObserver(renderCharts).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  }

  init().catch((err) => {
    console.error(err);
    document.querySelector(".dek").textContent = "Couldn't load the data. Serve this folder over HTTP (python3 -m http.server) rather than opening the file directly.";
  });
})();
