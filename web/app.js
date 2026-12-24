/* AirSense front end. Everything on screen comes from /api/live and /api/place. */
const $ = (s) => document.querySelector(s);
const css = getComputedStyle(document.documentElement);
const COLORS = ["--l0", "--l1", "--l2", "--l3"].map((v) => css.getPropertyValue(v).trim());
const LEVELS = [["Low", 0], ["Moderate", 50], ["High", 75], ["Very high", 90]];
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const PHONE = matchMedia("(max-width: 760px)");
const HOME = [[87.9, 21.85], [97.5, 29.55]];

const S = { fires: null, outlook: null, day: null, place: null, view: "relief", tilt: false, playing: null, only: null };
let map, pin, states, outline, placeRequest = 0;

/* ---------- small helpers ---------- */
function el(tag, attrs = {}, ...kids) {
  const svg = ["svg", "path", "line", "circle", "text", "rect", "use", "g"].includes(tag);
  const n = svg ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "style") n.style.cssText = v;
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...kids.filter((k) => k !== null && k !== undefined));
  return n;
}
const icon = (name) => el("svg", { class: "i", "aria-hidden": "true" }, el("use", { href: `#i-${name}` }));
const rank = (s) => LEVELS.reduce((r, [, floor], i) => (s >= floor ? i : r), 0);
const lvl = (s) => el("span", { class: "lvl", style: `--c:${s === null ? "transparent" : COLORS[rank(s)]}` }, s === null ? (S.outlook?.data || S.outlook?.error ? "No data" : "Loading") : LEVELS[rank(s)][0]);
const asDate = (iso) => new Date(`${iso}T12:00:00+05:30`);
const fmt = (iso, o) => asDate(iso).toLocaleDateString("en-GB", { timeZone: "Asia/Kolkata", ...o });
const today = () => S.outlook?.data?.today ?? new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const shiftDay = (iso, n) => new Date(asDate(iso).getTime() + n * 864e5).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const dayList = () => S.outlook?.data?.days ?? Array.from({ length: 13 }, (_, i) => shiftDay(today(), i - 6));
const dayWord = (d) => (d === today() ? "today" : d === shiftDay(today(), -1) ? "yesterday" : `on ${fmt(d, { weekday: "long", day: "numeric", month: "long" })}`);
const clock = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });
function ago(iso) {
  const m = Math.max(0, Math.round((Date.now() - new Date(iso)) / 6e4));
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 48 * 60 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
}
function km(a, b, c, d) {
  const r = Math.PI / 180;
  const h = Math.sin(((c - a) * r) / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin(((d - b) * r) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
}
function bearing(a, b, c, d) {
  const names = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];
  const t = Math.atan2((d - b) * Math.cos((a * Math.PI) / 180), c - a) * (180 / Math.PI);
  return names[Math.round(((t + 360) % 360) / 45) % 8];
}
const allFires = () => S.fires?.data?.fires ?? [];
/* one entry per steady spot of the week, whatever day is chosen */
function steadySites() {
  const sites = [];
  for (const f of allFires()) {
    if (!f.steady) continue;
    const s = sites.find((s) => km(s.lat, s.lon, f.lat, f.lon) < 1.5);
    if (s) s.days.add(f.day);
    else sites.push({ ...f, days: new Set([f.day]) });
  }
  return sites.sort((a, b) => b.days.size - a.days.size);
}
const firesOn = (day) => allFires().filter((f) => f.day === day && !f.steady);

/* Satellites pass at about 01:30 and 13:30. A day counts as fully seen once data runs past 15:00. */
function coverage(day) {
  const through = S.fires?.data?.through;
  if (!through) return "none";
  const t = new Date(through);
  if (t >= new Date(`${day}T15:00:00+05:30`)) return "full";
  return t >= new Date(`${day}T00:30:00+05:30`) ? "part" : "none";
}

/* ---------- data ---------- */
async function getJSON(url) {
  const r = await fetch(url);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "The server did not answer.");
  return body;
}

async function poll() {
  let wait = 60e3;
  try {
    const live = await getJSON("/api/live");
    S.fires = live.fires;
    S.outlook = live.outlook;
    S.offline = false;
    if (!live.fires.data || !live.outlook.data) wait = 3e3;
    if (!S.picked || !dayList().includes(S.day)) {
      S.day = coverage(today()) === "none" && live.fires.data ? shiftDay(today(), -1) : today();
    }
  } catch {
    S.offline = true;
    wait = 15e3;
  }
  render();
  setTimeout(poll, wait);
}

/* ---------- panel ---------- */
function render() {
  renderFresh();
  if (!S.day) return;
  renderHeadline();
  renderStates();
  renderSites();
  renderStrip();
  if (S.place) renderPlace();
  drawFires();
  drawRisk();
  drawPhoto();
}

function renderFresh() {
  const f = S.fires;
  const node = $("#fresh");
  let text = "Connecting to the satellites…";
  let warn = false;
  if (S.offline) [text, warn] = ["Connection lost, retrying", true];
  else if (f?.data) {
    warn = f.stale || S.outlook?.stale && !!S.outlook.data;
    text = f.stale ? `NASA data is from ${ago(f.updated)}` : S.outlook?.data && S.outlook.stale ? `Weather is from ${ago(S.outlook.updated)}` : `Checked ${ago(f.updated)}`;
  } else if (f?.error) [text, warn] = ["NASA fire data is not reachable", true];
  if (node.textContent !== text) node.textContent = text;
  node.classList.toggle("warn", warn);
}

function renderHeadline() {
  const n = $("#count"), t = $("#count-text");
  const future = S.day > today();
  n.classList.toggle("word", future);
  n.parentNode.classList.toggle("ahead", future);
  n.classList.toggle("none", !future && !!S.fires?.data && coverage(S.day) === "none");
  if (future) {
    const s = S.outlook?.data?.region[S.outlook.data.days.indexOf(S.day)] ?? null;
    n.textContent = s === null ? "–" : LEVELS[rank(s)][0];
    t.textContent = `fire weather expected ${dayWord(S.day)}`;
  } else if (!S.fires?.data) {
    n.textContent = "–";
    t.textContent = S.fires?.error ? "Live fires are unavailable. Trying again." : "Loading live fires";
  } else {
    const c = coverage(S.day), k = firesOn(S.day).length;
    n.textContent = c === "none" ? "–" : k.toLocaleString("en-IN");
    t.textContent = c === "none" ? `No satellite pass yet ${dayWord(S.day)}`
      : `${k === 1 ? "fire" : "fires"} seen by satellite ${dayWord(S.day)}${c === "part" ? " so far" : ""}`;
  }
}

function renderStates() {
  if (!states) return;
  const future = S.day > today(), seen = !future && S.fires?.data && coverage(S.day) !== "none";
  const counts = {};
  if (seen) for (const f of firesOn(S.day)) counts[f.state] = (counts[f.state] || 0) + 1;
  const o = S.outlook?.data, i = o ? o.days.indexOf(S.day) : -1;
  const rows = states.map((name) => ({ name, n: counts[name] || 0, s: o?.states[name]?.[i] ?? null }));
  rows.sort((a, b) => b.n - a.n || (b.s ?? -1) - (a.s ?? -1) || a.name.localeCompare(b.name));
  const top = Math.max(1, ...rows.map((r) => r.n));
  $("#col-fires").textContent = future ? "" : "Fires";
  const focused = document.activeElement?.dataset?.state;
  $("#states tbody").replaceChildren(...rows.map((r) => el("tr", { onclick: () => flyState(r.name) },
    el("td", {}, el("button", { "data-state": r.name, "aria-label": `Zoom to ${r.name}` }, r.name)),
    el("td", {}, seen ? el("div", { class: "bar" }, r.n ? el("i", { style: `width:${Math.max(3, (r.n / top) * 36)}px` }) : null, String(r.n)) : ""),
    el("td", {}, lvl(r.s)))));
  if (focused) $(`#states [data-state="${focused}"]`)?.focus();
}

/* the two legend buttons: show only fires or only steady heat, press again for both */
function renderSites() {
  press("#k-fire", S.only === "fire");
  press("#k-steady", S.only === "steady");
  const box = $("#sites");
  if (S.only !== "steady") return box.replaceChildren();
  const sites = steadySites();
  box.replaceChildren(
    el("p", {}, !S.fires?.data ? "No live fire data yet." : !sites.length ? "No steady heat seen this week."
      : `${sites.length} ${sites.length === 1 ? "place" : "places"} glowed on five or more days this week. Most likely gas flares, kilns or factories, so they are not counted as fires.`),
    ...sites.map((s) => el("button", { onclick: () => { flyTo(s.lat, s.lon, 10); openPlace(s.lat, s.lon); } }, `${describe(s).title}, ${s.state}`)));
}
function showOnly(kind) {
  S.only = S.only === kind ? null : kind;
  renderSites();
  drawFires();
  if (S.only === "steady") $("#sites").scrollIntoView({ block: "nearest" });
  const sites = S.only === "steady" ? steadySites() : [];
  const area = sites.length ? sites.reduce((b, s) => b.extend([s.lon, s.lat]), new maplibregl.LngLatBounds()) : HOME;
  map?.fitBounds(area, { padding: padding(), pitch: S.tilt ? 50 : 0, duration: REDUCED ? 0 : 1200, maxZoom: 8.5 });
}

function renderStrip() {
  const days = dayList(), o = S.outlook?.data;
  const counts = days.map((d) => (d > today() || !S.fires?.data || coverage(d) === "none" ? null : firesOn(d).length));
  const top = Math.max(1, ...counts.filter((c) => c !== null));
  $("#days").replaceChildren(...days.map((d, i) => {
    const s = o?.region[i] ?? null, ahead = d > today();
    const name = d === today() ? (PHONE.matches ? "Now" : "Today") : fmt(d, { weekday: "short" }).slice(0, PHONE.matches ? 2 : 3);
    const label = `${fmt(d, { weekday: "long", day: "numeric", month: "long" })}. ${counts[i] !== null ? `${counts[i]} fires. ` : ""}${s !== null ? `${LEVELS[rank(s)][0]} fire weather${ahead ? " expected" : ""}.` : ""}`;
    return el("button", { class: `day${ahead ? " ahead" : ""}`, role: "option", tabindex: -1, id: `d-${d}`, "aria-selected": String(d === S.day), "aria-label": label, title: label, onclick: () => { stop(); setDay(d); $("#days").focus({ preventScroll: true }); } },
      el("span", { class: "n" }, counts[i] === null ? "" : String(counts[i]), counts[i] ? el("i", { style: `height:${Math.max(2, (counts[i] / top) * 20)}px` }) : null),
      el("span", { class: "band", style: `--c:${s === null ? "transparent" : COLORS[rank(s)]}` }),
      el("span", { class: "d" }, name, el("small", {}, fmt(d, { day: "numeric", month: "short" }))));
  }));
  $("#days").setAttribute("aria-activedescendant", `d-${S.day}`);
}

function setDay(d) {
  S.picked = true;
  S.day = d;
  render();
}
function stop() {
  clearInterval(S.playing);
  S.playing = null;
  $("#play use").setAttribute("href", "#i-play");
  $("#play").setAttribute("aria-label", "Play the days");
}
function play() {
  if (S.playing) return stop();
  const step = () => {
    const days = dayList(), i = days.indexOf(S.day);
    if (i === days.length - 1) return stop();
    setDay(days[i + 1]);
  };
  if (dayList().indexOf(S.day) === dayList().length - 1) setDay(dayList()[0]);
  S.playing = setInterval(step, 1300);
  $("#play use").setAttribute("href", "#i-pause");
  $("#play").setAttribute("aria-label", "Pause");
}

/* ---------- one place ---------- */
async function openPlace(lat, lon, name = null) {
  const id = ++placeRequest;
  S.place = { lat, lon, name, loading: true };
  $("#overview").hidden = true;
  $("#place").hidden = false;
  $("#panel").scrollTop = 0;
  if (map) {
    pin ??= new maplibregl.Marker({ element: el("div", { class: "pin" }), opacityWhenCovered: "1" });
    pin.setLngLat([lon, lat]).addTo(map);
  }
  renderPlace();
  try {
    const data = await getJSON(`/api/place?lat=${lat.toFixed(3)}&lon=${lon.toFixed(3)}`);
    if (id === placeRequest) S.place = { lat, lon, name, data };
  } catch (e) {
    if (id === placeRequest) S.place = { lat, lon, name, error: e.message };
  }
  if (id === placeRequest) renderPlace();
}
function closePlace() {
  placeRequest++;
  S.place = null;
  pin?.remove();
  $("#place").hidden = true;
  $("#overview").hidden = false;
}

function describe(p) {
  const t = towns.map((t) => ({ ...t, d: km(t.lat, t.lon, p.lat, p.lon) })).sort((a, b) => a.d - b.d)[0];
  const near = !t ? "" : t.d < 4 ? t.name : `${Math.round(t.d)} km ${bearing(t.lat, t.lon, p.lat, p.lon)} of ${t.name}`;
  return { title: p.name ?? (near ? near[0].toUpperCase() + near.slice(1) : `${p.lat.toFixed(2)}° N, ${p.lon.toFixed(2)}° E`), near };
}

function renderPlace() {
  const p = S.place, box = $("#place"), { title, near } = describe(p);
  const state = p.data?.state;
  const kids = [
    el("button", { class: "back", onclick: closePlace }, icon("back"), "All states"),
    el("h2", {}, title),
    el("p", { class: "where" }, [p.name && near !== p.name ? near : null, state].filter(Boolean).join(", ")),
  ];
  if (steadySites().some((s) => km(s.lat, s.lon, p.lat, p.lon) < 1.5)) kids.push(el("p", { class: "note" }, "Steady heat was seen here on five or more days this week. Most likely a gas flare, kiln or factory, so it is not counted as a fire."));
  if (p.loading) kids.push(el("p", { class: "note", role: "status" }, "Getting the weather here…"));
  else if (p.error) {
    kids.push(el("p", { class: "note", role: "alert" }, p.error),
      el("button", { class: "back", onclick: () => openPlace(p.lat, p.lon, p.name) }, "Try again"));
  } else {
    const d = p.data.days.find((x) => x.day === S.day);
    if (p.data.above_trees) kids.push(el("p", { class: "note" }, `At ${p.data.elevation.toLocaleString("en-IN")} m this is above the tree line, so there is little to burn.`));
    else if (!d) kids.push(el("p", { class: "note" }, "No weather for this day."));
    else {
      const now = lvl(d.score);
      now.classList.add("now");
      now.append(" fire weather");
      kids.push(now,
        el("p", {}, `${d.day > today() ? "Expected to be more" : "More"} fire-prone than ${d.score} of 100 ordinary days.`),
        chart(p.data.days),
        el("div", { class: "facts" },
          fact("temp", `${Math.round(d.temperature)} °C`, "highest that day"), fact("drop", `${Math.round(d.humidity)}%`, "humidity"),
          fact("rain", d.dry_days >= 28 ? "4+ weeks" : d.dry_days === 0 ? "Rain that day" : `${d.dry_days} ${d.dry_days === 1 ? "day" : "days"}`, d.dry_days === 0 ? `${d.rain} mm` : "without rain"),
          fact("wind", `${Math.round(d.wind_speed)} km/h`, "strongest wind")),
        el("h3", {}, "What drives it"), why(d.reasons), nearestFire(p));
    }
  }
  box.replaceChildren(...kids.filter(Boolean));
}
const fact = (i, big, small) => el("div", {}, icon(i), el("span", {}, el("b", {}, big), el("span", {}, small)));

const WORDS = { "Hot, dry air": ["Hot, dry air", "Cool, moist air"], "Recent rain": ["Little recent rain", "Recent rain"], Wind: ["Wind", "Light wind"] };
function why(reasons) {
  const top = Math.max(1.5, ...Object.values(reasons).map(Math.abs));
  const rows = Object.entries(reasons).map(([k, v]) => [WORDS[k][v > 0 ? 0 : 1], v]).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
  return el("div", { class: "why" },
    ...rows.flatMap(([name, v]) => [el("span", {}, name),
      el("div", { class: "track", role: "img", "aria-label": `${name} ${Math.abs(v) < 0.05 ? "is typical" : v > 0 ? "raises the risk" : "lowers the risk"}` },
        el("i", { class: v > 0 ? "up" : "down", style: `width:${(Math.abs(v) / top) * 48}%` }))]),
    el("div", { class: "ends" }, el("span", {}, "lowers risk"), el("span", {}, "raises risk")));
}

function nearestFire(p) {
  if (!S.fires?.data || S.day > today() || coverage(S.day) === "none") return null;
  const f = firesOn(S.day).map((f) => ({ ...f, d: km(p.lat, p.lon, f.lat, f.lon) })).sort((a, b) => a.d - b.d)[0];
  return el("p", { class: "note" }, f ? `Nearest fire seen ${dayWord(S.day)}: ${f.d < 1 ? "under 1" : Math.round(f.d)} km ${f.d < 1 ? "away" : bearing(p.lat, p.lon, f.lat, f.lon)}.` : `No fires seen in the Northeast ${dayWord(S.day)}.`);
}

function chart(days) {
  const W = 296, H = 96, L = 0, B = 74, T = 8;
  const x = (i) => L + 6 + (i * (W - 12)) / (days.length - 1), y = (s) => B - (s / 100) * (B - T);
  const svg = el("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Fire weather score by day: ${days.map((d) => `${fmt(d.day, { weekday: "short", day: "numeric" })} ${d.score}`).join(", ")}` });
  for (const [, floor] of LEVELS.slice(1)) svg.append(el("line", { x1: 0, x2: W, y1: y(floor), y2: y(floor), stroke: "#e4d8c0" }));
  svg.append(el("line", { x1: 0, x2: W, y1: B, y2: B, stroke: "#b9ab90" }));
  const path = (from, to) => days.slice(from, to + 1).map((d, k) => `${k ? "L" : "M"}${x(from + k).toFixed(1)} ${y(d.score).toFixed(1)}`).join("");
  const split = Math.max(0, days.findIndex((d) => d.day === today()));
  const line = { fill: "none", stroke: "#2b241a", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" };
  svg.append(el("path", { d: path(0, split), ...line }), el("path", { d: path(split, days.length - 1), ...line, "stroke-dasharray": "2 5" }));
  days.forEach((d, i) => {
    const on = d.day === S.day;
    if (on) {
      svg.append(el("circle", { cx: x(i), cy: y(d.score), r: 5.500, fill: COLORS[rank(d.score)], stroke: "#fffcf5", "stroke-width": 2 }));
    }
    if (on || d.day === today() || i === 0 || i === days.length - 1) {
      const sel = days.findIndex((q) => q.day === S.day);
      if (on || Math.abs(sel - i) > 2) svg.append(el("text", { x: x(i), y: H - 6, "text-anchor": i === 0 ? "start" : i === days.length - 1 ? "end" : "middle", style: on ? "font-weight:650;fill:#2b241a" : "" }, d.day === today() ? "Today" : fmt(d.day, { day: "numeric", month: "short" })));
    }
    const hit = el("rect", { x: x(i) - 12, y: 0, width: 24, height: H, fill: "transparent", style: "cursor:pointer", onclick: () => { stop(); setDay(d.day); } });
    hit.append(Object.assign(document.createElementNS("http://www.w3.org/2000/svg", "title"), { textContent: `${d.score}, ${d.level}. ${fmt(d.day, { weekday: "long", day: "numeric", month: "long" })}` }));
    svg.append(hit);
  });
  return svg;
}

/* ---------- search ---------- */
let towns = [], searchTimer, searchId = 0;
function search(text) {
  clearTimeout(searchTimer);
  const id = ++searchId, q = text.trim(), box = $("#hits");
  if (q.length < 2) return void (box.hidden = true);
  searchTimer = setTimeout(async () => {
    let hits = towns.filter((t) => t.name.toLowerCase().startsWith(q.toLowerCase())).map((t) => ({ ...t, sub: "" })), failed = false;
    try {
      const r = await getJSON(`https://geocoding-api.open-meteo.com/v1/search?count=30&countryCode=IN&name=${encodeURIComponent(q)}`);
      const found = (r.results ?? []).filter((x) => states.includes(x.admin1))
        .map((x) => ({ name: x.name, lat: x.latitude, lon: x.longitude, sub: [x.admin2, x.admin1].filter(Boolean).join(", ") }));
      hits = [...found, ...hits.filter((h) => !found.some((f) => f.name === h.name))];
    } catch { failed = true; }
    if (id !== searchId) return;
    box.replaceChildren(...(hits.length ? hits.slice(0, 6).map((h) => el("li", {}, el("button", { type: "button", onclick: () => pick(h) }, h.name, h.sub ? el("span", {}, `  ${h.sub}`) : null)))
      : [el("li", {}, el("p", {}, failed ? "Search is not reachable. Click the map instead." : "No such place in the eight Northeast states."))]));
    box.hidden = false;
  }, 220);
}
function pick(h) {
  searchId++;
  $("#hits").hidden = true;
  $("#q").value = h.name;
  $("#q").blur();
  flyTo(h.lat, h.lon, 9.5);
  openPlace(h.lat, h.lon, h.name);
}

/* ---------- map ---------- */
const padding = () => (PHONE.matches ? { top: 60, left: 8, right: 8, bottom: 14 } : { top: 150, left: $("#panel").offsetWidth + 40, right: 30, bottom: 145 });
const offset = () => { const p = padding(); return [(p.left - p.right) / 2, (p.top - p.bottom) / 2]; };
const photoTiles = (day) => [`https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_NOAA20_CorrectedReflectance_TrueColor/default/${day}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg`];
/* the photo is taken around 13:30; until it is published, show the day before */
function photoDay() {
  const latest = coverage(today()) === "full" ? today() : shiftDay(today(), -1);
  return S.day > latest ? latest : S.day;
}
function flyTo(lat, lon, zoom) {
  map?.flyTo({ center: [lon, lat], zoom: Math.max(zoom, map.getZoom()), pitch: S.tilt ? 58 : 0, offset: offset(), duration: REDUCED ? 0 : 1800 });
}
function boundsOf(name) {
  const f = geo.features.find((f) => f.properties.name === name), b = new maplibregl.LngLatBounds();
  const walk = (c) => (typeof c[0] === "number" ? b.extend(c) : c.forEach(walk));
  walk(f.geometry.coordinates);
  return b;
}
function flyState(name) {
  map?.fitBounds(boundsOf(name), { padding: padding(), pitch: S.tilt ? 50 : 0, duration: REDUCED ? 0 : 1500, maxZoom: 9 });
}

const mercY = (lat) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
const RB = { w: 87.7, e: 97.8, s: 21.6, n: 29.85 }; // box of the drawn risk layer
const riskCanvas = Object.assign(document.createElement("canvas"), { width: 900, height: Math.round((900 * (mercY(RB.n) - mercY(RB.s))) / (((RB.e - RB.w) * Math.PI) / 180)) });
let riskKey = "", riskCount = 0;

function drawRisk() {
  if (!map?.getLayer("shade")) return;
  const o = S.outlook?.data, i = o ? o.days.indexOf(S.day) : -1, key = `${S.outlook?.updated}|${S.day}`;
  if (key === riskKey) return;
  riskKey = key;
  const ctx = riskCanvas.getContext("2d"), { width: W, height: H } = riskCanvas;
  ctx.clearRect(0, 0, W, H);
  if (i >= 0) {
    const step = 0.25, at = new Map(o.cells.map((c) => [`${Math.round(c.lat / step - 0.5)},${Math.round(c.lon / step - 0.5)}`, c.s[i]]));
    const rgb = COLORS.map((c) => [1, 3, 5].map((k) => parseInt(c.slice(k, k + 2), 16))), alpha = [130, 170, 190, 205];
    const img = ctx.createImageData(W, H), top = mercY(RB.n), span = top - mercY(RB.s);
    for (let py = 0; py < H; py++) {
      const lat = ((2 * Math.atan(Math.exp(top - ((py + 0.5) / H) * span)) - Math.PI / 2) * 180) / Math.PI;
      const gy = lat / step - 0.5, y0 = Math.floor(gy), fy = gy - y0;
      for (let px = 0; px < W; px++) {
        const gx = (RB.w + ((px + 0.5) / W) * (RB.e - RB.w)) / step - 0.5, x0 = Math.floor(gx), fx = gx - x0;
        let sum = 0, weight = 0; // blend the four nearest forecast points that exist
        for (let a = 0; a < 2; a++) for (let b = 0; b < 2; b++) {
          const v = at.get(`${y0 + a},${x0 + b}`), w = (a ? fy : 1 - fy) * (b ? fx : 1 - fx);
          if (v !== undefined && v !== null && w > 0) { sum += v * w; weight += w; }
        }
        if (!weight) continue;
        const r = rank(sum / weight), k = (py * W + px) * 4;
        img.data.set([...rgb[r], alpha[r]], k);
      }
    }
    ctx.putImageData(img, 0, 0);
    ctx.globalCompositeOperation = "destination-in"; // keep only what is inside the Northeast
    ctx.beginPath();
    for (const poly of outline.geometry.coordinates) for (const ring of poly) {
      ring.forEach(([lo, la], k) => ctx[k ? "lineTo" : "moveTo"](((lo - RB.w) / (RB.e - RB.w)) * W, ((top - mercY(la)) / span) * H));
      ctx.closePath();
    }
    ctx.fill("evenodd");
    ctx.globalCompositeOperation = "source-over";
  }
  showRisk();
}
/* Each drawing gets its own layer, and older ones go only once the new one is on screen.
   (Changing the image of one layer let a slow old image overwrite a newer one.) */
function showRisk() {
  const n = ++riskCount, id = `risk-${n}`;
  map.addSource(id, { type: "image", url: riskCanvas.toDataURL(), coordinates: [[RB.w, RB.n], [RB.e, RB.n], [RB.e, RB.s], [RB.w, RB.s]] });
  map.addLayer({ id, type: "raster", source: id, paint: { "raster-opacity": S.view === "photo" ? 0 : 0.86, "raster-fade-duration": 0 } }, "shade");
  const tidy = () => {
    if (!map.getSource(id)) return map.off("sourcedata", tidy);
    if (!map.isSourceLoaded(id)) return;
    map.off("sourcedata", tidy);
    for (const old of riskLayers()) if (Number(old.slice(5)) < n) { map.removeLayer(old); map.removeSource(old); }
  };
  map.on("sourcedata", tidy);
}
const riskLayers = () => map.getLayersOrder().filter((l) => l.startsWith("risk-"));

function drawFires() {
  if (!map?.getSource("fires")) return;
  const steadyOnly = S.only === "steady";
  const list = steadyOnly ? steadySites() : S.day > today() ? [] : allFires().filter((f) => f.day === S.day);
  for (const [id, show] of [["glow", !steadyOnly], ["fire", !steadyOnly], ["steady", S.only !== "fire"]]) map.setLayoutProperty(id, "visibility", show ? "visible" : "none");
  map.setPaintProperty("steady", "circle-radius", steadyOnly ? 8 : 4.5);
  map.setPaintProperty("steady", "circle-stroke-width", steadyOnly ? 3 : 1.8);
  map.getSource("fires").setData({ type: "FeatureCollection", features: list.map((f, i) => ({ type: "Feature", id: i, properties: { ...f, days: f.days?.size ?? 0, by: f.by.join(" and ") }, geometry: { type: "Point", coordinates: [f.lon, f.lat] } })) });
}
let photoShown = "";
function drawPhoto() {
  if (!map?.getSource("photo")) return;
  const on = S.view === "photo";
  document.body.classList.toggle("photo", on);
  for (const [id, show] of [["photo", on], ["tint", !on], ["shade", !on]]) map.setLayoutProperty(id, "visibility", show ? "visible" : "none");
  for (const id of riskLayers()) map.setPaintProperty(id, "raster-opacity", on ? 0 : 0.86);
  map.setPaintProperty("mask", "fill-opacity", on ? 0.35 : 0.72);
  map.setPaintProperty("beyond", "line-color", on ? "#ffffff" : "#8a7a5c");
  map.setPaintProperty("borders", "line-color", on ? "#ffffff" : "#5a4a30");
  if (on && photoShown !== photoDay()) map.getSource("photo").setTiles(photoTiles((photoShown = photoDay())));
}

let geo, beyond;
/* neighbours, so that Sikkim and Assam do not look cut off from the rest of the map */
const BEYOND = [["West Bengal", 88.8, 26.55], ["Bihar", 86.7, 25.9], ["Nepal", 86.9, 27.2], ["Bhutan", 90.4, 27.4], ["Bangladesh", 90.0, 24.3], ["Myanmar", 95.7, 23.7], ["China", 91.6, 29.0]];
function buildMap() {
  outline = geo.features.find((f) => f.properties.name === "outline");
  const polys = geo.features.filter((f) => f.properties.name !== "outline");
  const world = [[60, 5], [125, 5], [125, 50], [60, 50], [60, 5]];
  map = new maplibregl.Map({
    container: "map", bounds: HOME, fitBoundsOptions: { padding: padding() }, minZoom: 4.5, maxZoom: 12.5, maxPitch: 70,
    maxBounds: [[78, 14], [107, 37]], attributionControl: false, dragRotate: true,
    style: {
      version: 8,
      sources: {
        dem: { type: "raster-dem", tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"], encoding: "terrarium", tileSize: 256, maxzoom: 12, attribution: 'Terrain: <a href="https://registry.opendata.aws/terrain-tiles/">Mapzen/AWS</a>' },
        dem3d: { type: "raster-dem", tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"], encoding: "terrarium", tileSize: 256, maxzoom: 11 },
        photo: { type: "raster", tiles: photoTiles(shiftDay(today(), -1)), tileSize: 256, maxzoom: 9, attribution: "Photo: NASA GIBS" },
        mask: { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [world, ...outline.geometry.coordinates.map((p) => p[0])] } } },
        states: { type: "geojson", data: { type: "FeatureCollection", features: polys }, attribution: 'Boundaries: <a href="https://github.com/datameet/maps">DataMeet</a>' },
        outline: { type: "geojson", data: outline },
        beyond: { type: "geojson", data: beyond },
        fires: { type: "geojson", data: { type: "FeatureCollection", features: [] }, attribution: 'Fires: <a href="https://firms.modaps.eosdis.nasa.gov/">NASA FIRMS</a>' },
      },
      layers: [
        { id: "bg", type: "background", paint: { "background-color": "#e6dcc4" } },
        { id: "tint", type: "color-relief", source: "dem", paint: { "color-relief-color": ["interpolate", ["linear"], ["elevation"], -10, "#b9cdd0", 1, "#d5d9b4", 150, "#cfd6a9", 600, "#c2c998", 1500, "#cdbf94", 2800, "#cbb08a", 4000, "#d9cdb8", 5200, "#f7f4ec"] } },
        { id: "photo", type: "raster", source: "photo", layout: { visibility: "none" }, paint: { "raster-fade-duration": 250 } },
        { id: "shade", type: "hillshade", source: "dem", paint: { "hillshade-exaggeration": 0.55, "hillshade-shadow-color": "#3d2c14", "hillshade-highlight-color": "#fff8e6", "hillshade-accent-color": "#6b5330" } },
        { id: "mask", type: "fill", source: "mask", paint: { "fill-color": "#eadfcb", "fill-opacity": 0.72 } },
        { id: "borders", type: "line", source: "states", paint: { "line-color": "#5a4a30", "line-width": 1.4, "line-opacity": 0.9 } },
        { id: "beyond", type: "line", source: "beyond", paint: { "line-color": "#8a7a5c", "line-width": 1.1, "line-dasharray": [3, 2] } },
        { id: "edge", type: "line", source: "outline", paint: { "line-color": "#2b241a", "line-width": 1.6 } },
        { id: "steady", type: "circle", source: "fires", filter: ["==", ["get", "steady"], true], paint: { "circle-radius": 4.5, "circle-color": "rgba(255,252,245,.65)", "circle-stroke-color": "#5d5548", "circle-stroke-width": 1.800 } },
        { id: "glow", type: "circle", source: "fires", filter: ["!=", ["get", "steady"], true], paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, ["interpolate", ["linear"], ["get", "power"], 0, 9, 60, 20], 10, ["interpolate", ["linear"], ["get", "power"], 0, 22, 60, 46]], "circle-color": "#ff4a1c", "circle-blur": 1, "circle-opacity": 0.55 } },
        { id: "fire", type: "circle", source: "fires", filter: ["!=", ["get", "steady"], true], paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, ["interpolate", ["linear"], ["get", "power"], 0, 3, 60, 6], 10, ["interpolate", ["linear"], ["get", "power"], 0, 5, 60, 10]], "circle-color": "#c81e0f", "circle-stroke-color": "#fff6df", "circle-stroke-width": 1.300 } },
      ],
    },
  });
  map.addControl(new maplibregl.AttributionControl({ compact: PHONE.matches, customAttribution: 'Weather: <a href="https://open-meteo.com/">Open-Meteo</a>' }), "bottom-right");
  map.touchZoomRotate.enableRotation();
  if (PHONE.matches) map.once("load", () => $(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"));
  PHONE.addEventListener("change", () => { map.resize(); map.fitBounds(HOME, { padding: padding(), duration: 0 }); renderStrip(); });

  for (const f of polys) label("state", f.properties.name, ...f.properties.label);
  for (const [name, lon, lat] of BEYOND) label("beyond", name, lon, lat);
  for (const t of towns) label(`town${t.major ? "" : " minor"}`, t.name, t.lon, t.lat, "left");
  const zoomClass = () => {
    document.body.classList.toggle("zoomed-out", map.getZoom() < 7.2);
    document.body.classList.toggle("far", map.getZoom() < 5.7);
  };
  map.on("zoom", zoomClass);
  zoomClass();

  const tip = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12 });
  const near = (e) => map.queryRenderedFeatures([[e.point.x - 9, e.point.y - 9], [e.point.x + 9, e.point.y + 9]], { layers: ["fire", "steady"] })[0];
  map.on("mousemove", (e) => {
    const f = near(e);
    map.getCanvas().style.cursor = "pointer";
    if (!f) return void tip.remove();
    const p = f.properties;
    tip.setLngLat(f.geometry.coordinates).setDOMContent(el("div", {},
      el("b", {}, p.steady ? "Steady heat, likely a flare or kiln" : `${p.power} MW fire`),
      `Last seen ${clock(p.seen)}, ${fmt(p.day, { day: "numeric", month: "short" })}`, el("br"), `by ${p.by}`)).addTo(map);
  });
  map.on("mouseout", () => tip.remove());
  map.on("click", (e) => {
    const f = near(e), [lon, lat] = f ? f.geometry.coordinates : [e.lngLat.lng, e.lngLat.lat];
    if (!inside(lon, lat)) return;
    $("#hits").hidden = true;
    openPlace(lat, lon);
    if (f) flyTo(lat, lon, 9);
  });
  map.once("style.load", render);
  if (!REDUCED) pulse();
}
function label(cls, text, lon, lat, anchor = "center") {
  new maplibregl.Marker({ element: el("div", { class: cls }, text), opacityWhenCovered: "1", anchor, offset: anchor === "left" ? [-3, 0] : [0, 0] }).setLngLat([lon, lat]).addTo(map);
}
function inside(lon, lat) {
  return outline.geometry.coordinates.some((poly) => {
    let hit = false;
    const r = poly[0];
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
      if (r[i][1] > lat !== r[j][1] > lat && lon < ((r[j][0] - r[i][0]) * (lat - r[i][1])) / (r[j][1] - r[i][1]) + r[i][0]) hit = !hit;
    }
    return hit;
  });
}
/* a slow breath on the fires; paused when the tab is hidden or there is nothing to show */
function pulse() {
  setInterval(() => {
    if (document.hidden || !map.getLayer("glow") || S.day > today() || map.isMoving()) return;
    map.setPaintProperty("glow", "circle-opacity", 0.5 + 0.18 * Math.sin(Date.now() / 700));
  }, 120);
}

/* ---------- about ---------- */
async function about() {
  const body = $("#about-body");
  $("#about").showModal();
  const link = (t, u) => el("a", { href: u, target: "_blank", rel: "noopener" }, t);
  const kids = [
    el("p", {}, "This is a student research project, not an official warning. For alerts, follow the ", link("Forest Survey of India", "https://fsi.nic.in/"), " and your state forest department."),
    el("h3", {}, "Fires"),
    el("p", {}, "NASA satellites (NOAA-20, NOAA-21, Suomi NPP, Terra and Aqua) look for heat a few times a day. New passes appear here within hours. Detections within 1 km on the same day count as one fire. Cloud and thick smoke can hide fires. A spot that glows on five or more days of the week is most likely a gas flare, kiln or factory, so it is marked separately and not counted. The satellites cannot tell a forest fire from a burning field."),
  ];
  const feeds = S.fires?.data?.feeds?.filter((f) => !f.latest);
  if (feeds?.length) kids.push(el("p", {}, `Sending no data right now: ${feeds.map((f) => f.name).join(", ")}.`));
  kids.push(el("h3", {}, "Fire weather"));
  try {
    const m = await getJSON("/api/model"), r = m.results[m.chosen];
    kids.push(
      el("p", {}, `A model compared the weather on ${m.fire_days} days when NASA saw vegetation fires (${m.years[0]} to ${m.years[1]}) with ${m.ordinary_days} ordinary days at the same places. The score says how many of 100 ordinary days were less fire-prone. It is not the chance that a fire will start, and it cannot say where one will: people light most fires here.`),
      el("table", {}, el("tbody", {},
        el("tr", {}, el("th", { scope: "row" }, "Past fires that fell on High or Very high days"), el("td", {}, `${m.fires_above_rank["75"]}%`)),
        el("tr", {}, el("th", { scope: "row" }, "Tells a fire day from an ordinary day, in years it never saw"), el("td", {}, `AUC ${r.auc_unseen_year}`)),
        el("tr", {}, el("th", { scope: "row" }, "Same test against days from the same weeks (0.5 is guessing)"), el("td", {}, `AUC ${r.auc_same_season}`)))));
  } catch { kids.push(el("p", {}, "The model details could not be loaded.")); }
  kids.push(el("p", { class: "note" }, "Weather: Open-Meteo (CC BY 4.0), renewed every six hours. Place search is also sent to Open-Meteo. State boundaries: DataMeet, CC BY 4.0. Place names: GeoNames, CC BY 4.0. Satellite photo: NASA GIBS, NOAA-20."));
  body.replaceChildren(...kids);
}

/* ---------- start ---------- */
function press(id, on) { $(id).setAttribute("aria-pressed", String(on)); }
function setView(v) {
  S.view = v;
  press("#b-relief", v === "relief");
  press("#b-sat", v === "photo");
  drawPhoto();
}
$("#b-relief").onclick = () => setView("relief");
$("#b-sat").onclick = () => setView("photo");
$("#k-fire").onclick = () => showOnly("fire");
$("#k-steady").onclick = () => showOnly("steady");
$("#b-tilt").onclick = () => {
  if (!map) return;
  S.tilt = !S.tilt;
  press("#b-tilt", S.tilt);
  map.setTerrain(S.tilt ? { source: "dem3d", exaggeration: 1.6 } : null);
  // a click on the map can cancel the move half way; finish it, or the flat camera sits inside the hills
  map.once("moveend", () => { if (S.tilt && map.getPitch() < 50) map.jumpTo({ pitch: 58 }); });
  const view = map.cameraForBounds(HOME, { padding: padding() });
  const wide = map.getZoom() < view.zoom + 0.8, at = S.place ? [S.place.lon, S.place.lat] : [93.4, 26.5];
  map.easeTo({ pitch: S.tilt ? 58 : 0, bearing: 0, offset: S.tilt || S.place ? offset() : [0, 0], duration: REDUCED ? 0 : 1400,
    ...(S.tilt && wide ? { center: at, zoom: view.zoom + (S.place ? 1.9 : 0.75) } : !S.tilt && !S.place ? { center: view.center, zoom: view.zoom } : {}) });
};
$("#b-info").onclick = about;
$("#about .x").onclick = () => $("#about").close();
$("#about").onclick = (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); };
$("#play").onclick = play;
$("#days").onkeydown = (e) => {
  const d = dayList(), i = d.indexOf(S.day), to = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: d.length - 1 }[e.key];
  if (to === undefined || !d[to]) return;
  e.preventDefault();
  stop();
  setDay(d[to]);
};
$("#q").oninput = (e) => search(e.target.value);
$("#search").onsubmit = (e) => { e.preventDefault(); $("#hits button")?.click(); };
addEventListener("click", (e) => { if (!e.target.closest("#search")) $("#hits").hidden = true; });
addEventListener("keydown", (e) => { if (e.key === "Escape") { $("#hits").hidden = true; if (S.place && !$("#about").open) closePlace(); } });
LEVELS.forEach(([name], i) => $("#legend-levels").append(el("li", { style: `--c:${COLORS[i]}` }, name)));

[geo, towns, beyond] = await Promise.all([getJSON("/web/data/ne_states.json"), getJSON("/web/data/towns.json"), getJSON("/web/data/neighbours.json")]);
states = geo.features.map((f) => f.properties.name).filter((n) => n !== "outline");
try { buildMap(); } catch (e) {
  console.error(e);
  map = null;
  $("#map").append(el("p", { style: "position:absolute;inset:45% 10% auto 45%" }, "This browser cannot draw the map (WebGL is off). The list and the days still work."));
}
poll();
