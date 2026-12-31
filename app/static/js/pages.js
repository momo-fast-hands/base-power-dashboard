import { BarChart, LineChart } from "./chart.js";
import {
  INCIDENTS, ago, evDoing, evEntries, fill, icon, legendOf, logEntries, miles, parts, stackedPower, batteryDoing, clock, dateOf, dayName, dayTime, facts, h, hardware, iconPath, incidentLength, kw, kwh, money, num, pagedTable, s, segments, shortDay,
  span, stepper, volts, when,
} from "./ui.js";

const RANGES = [["6h", "6 h"], ["24h", "24 h"], ["7d", "7 days"], ["30d", "30 days"], ["1y", "Year"]];
const panel = (title, ...children) => h("section.panel", null, title && h("h2", null, title), ...children);
const dot = (tone) => h(`span.dot.${tone}`);
const outageSpans = (list, end) => list.filter((i) => ["outage", "grid_support"].includes(i.type))
  .map((i) => ({ from: i.started_at, to: i.ended_at || end, color: i.type === "outage" ? "alert" : "grid" }));
const round = (v, d = 2) => (v === null || v === undefined ? null : Number(v.toFixed(d)));

// -- overview ---------------------------------------------------------------

function flowDiagram(live, solar, ev) {
  const down = solar || ev ? 118 : 0;
  const house = live ? live.home_kw - (live.ev_kw || 0) : null;
  const svg = s("svg", { class: "diagram", viewBox: `0 0 720 ${down ? 350 : 236}`, role: "img",
    "aria-label": `Grid ${kw(live?.grid_kw)}, house ${kw(house)}, battery ${kw(live?.battery_kw)}${ev ? `, car ${kw(live?.ev_kw)}` : ""}` });
  const y = 66 + down;
  const wire = (d, value, color, reverse) => {
    const width = Math.min(18, 5 + Math.abs(value || 0) * 1.6);
    svg.append(s("path", { class: "track", d, "stroke-width": width }));
    if (Math.abs(value || 0) >= 0.05) {
      const run = s("path", { class: reverse ? "run back" : "run", d, "stroke-width": width * 0.8, stroke: color });
      run.style.animationDuration = `${Math.max(0.5, 2.2 - Math.abs(value) * 0.25)}s`;
      svg.append(run);
    }
  };
  wire(`M165 ${y}H295`, live?.grid_kw, "#68baed", live?.grid_kw < 0);
  wire(`M425 ${y}H555`, live?.battery_kw, "#b2dd79", live?.battery_kw > 0);
  // Solar and the car share the space above the house when there are both.
  const [sunX, carX] = solar && ev ? [262, 458] : [360, 360];
  const above = (x) => (x === 360 ? `M360 100V${y - 64}` : `M${x + (360 - x) * 0.36} 94L${360 + (x - 360) * 0.4} ${y - 58}`);
  if (solar) wire(above(sunX), live?.solar_kw, "#f2c14e");
  if (ev) wire(above(carX), live?.ev_kw, "#cbb5ff", true);

  const node = (x, cy, name, value, label, icon, color, side) => {
    svg.append(
      s("circle", { cx: x, cy, r: name === "House" ? 56 : 46 }),
      s("g", { transform: `translate(${x - 26} ${cy - 26}) scale(2.17)`, color }, s("path", { class: "icon", d: iconPath(icon) })));
    const tx = side ? x + side * 60 : x;
    const ty = side ? cy - 4 : cy + 100;
    const anchor = side ? `text-anchor:${side > 0 ? "start" : "end"}` : "";
    svg.append(
      s("text", { class: "kw", x: tx, y: ty, style: anchor }, value),
      s("text", { x: tx, y: ty + 27, style: anchor }, label));
  };
  const grid = live?.grid_kw;
  const off = live && !["onGrid", "telemetryUnavailable", "unknown"].includes(live.state);
  node(100, y, "Grid", off ? "Down" : kw(grid), off ? "Grid outage" : grid < -0.05 ? "Sending to the grid" : grid >= 0.05 ? "From the grid" : "Grid is idle", "grid", off ? "#ffb4a8" : "#68baed");
  node(360, y, "House", kw(house), "House is using", "overview", "#ffffff");
  node(620, y, "Battery", kw(live?.battery_kw), batteryDoing(live), "battery", "#b2dd79");
  if (solar) node(sunX, 50, "Solar", kw(live?.solar_kw), "From solar", "solar", "#f2c14e", ev ? -1 : 1);
  if (ev) {
    node(carX, 50, "Car", kw(live?.ev_kw), ev.charging ? "Car is charging" : evDoing(ev), "ev", "#cbb5ff", 1);
    const tap = s("rect", { class: "tap", x: carX - 50, y: 0, width: 300, height: 100, fill: "transparent" });
    tap.addEventListener("click", (event) => { event.preventDefault(); location.hash = "ev"; });
    svg.append(tap);
  }
  return svg;
}

export function overview() {
  const flow = h("a.panel.flow", { href: "#power" });
  const charge = h("a.panel.charge", { href: "#battery" });
  const useHead = h("div.headline");
  const useChart = new LineChart("House power over the last 24 hours");
  const use = h("a.panel.use", { href: "#power" }, h("h2", null, "Used today"), useHead, useChart.el);
  const daysHead = h("div.headline");
  const daysChart = new BarChart("Energy used each day for two weeks");
  const fortnight = h("a.panel.fortnight", { href: "#energy" }, h("h2", null, "Last 14 days"), daysHead, daysChart.el);
  const grid = h("a.panel", { href: "#grid" });
  const events = h("a.panel", { href: "#events" });
  const el = h("div.page.overview", null, flow, charge, use, fortnight, h("div.stack.right", null, grid, events));
  let drawn;

  return {
    el,
    update(d) {
      const live = d.live;
      const off = live && live.state.startsWith("offGrid");
      flow.classList.toggle("outage", Boolean(off));
      // Rebuilding restarts the moving wires, so only do it when a number moved.
      const key = JSON.stringify([live?.grid_kw, live?.home_kw, live?.battery_kw, live?.solar_kw, live?.state, live?.ev_kw, d.site.has_solar, d.ev && [d.ev.connected, evDoing(d.ev)]]);
      if (key !== drawn) {
        fill(flow, h("h2", null, "Power right now"), flowDiagram(live, d.site.has_solar, d.ev?.connected ? d.ev : null));
        drawn = key;
      }

      const soc = live?.soc;
      fill(charge, 
        h("h2", null, "Battery"),
        h("div.headline", null,
          h("div.figure", null, num(soc, 0), h("small", null, "%")),
          h("div", null, h("div.doing", null, batteryDoing(live)),
            h("div.note", null, soc === null || soc === undefined ? "Charge not available"
              : `${live.soc_exact ? "" : "about "}${num((soc / 100) * d.capacity, 0)} of ${num(d.capacity, 1)} kWh`))),
        h(soc < 20 ? "div.level.low" : "div.level", null, h("i", { style: `width:${soc || 0}%` })),
        h("div.pair", null,
          h("div", null, h("strong", null, span(live?.backup_h * 3600)), h("span.note", null, "of backup at the current rate")),
          h("div", null, h("strong", null, span(live?.essential_h * 3600)), h("span.note", null, "running only essentials (750 W)"))));

      const today = d.today;
      const car = today?.ev || 0;
      const versus = d.yesterday_by_now ? today.home - car - d.yesterday_by_now : null;
      fill(useHead, 
        h("div.figure", null, num(today?.home, 1), h("small", null, "kWh")),
        today?.cost !== null && today?.cost !== undefined && h("div.figure", { style: "font-size:1.7rem" }, money(today.cost)),
        car > 0.05 ? h("span.note", null, `House ${num(today.home - car, 1)}, car ${num(car, 1)} kWh`)
        : d.ev?.connected && d.ev.session?.kwh > 0.05 ? h("span.note", null, `Car ${num(d.ev.session.kwh, 1)} kWh this charge, added hourly`)
        : versus !== null && h("span.note", null, `${num(Math.abs(versus), 1)} kWh ${versus > 0 ? "more" : "less"} than yesterday by this time`));
      useChart.set({
        t0: d.now - 86400, t1: d.now, gap: 1900, unit: "kW", digits: 1, floor: 0,
        t: d.usage.map((p) => p[0]), spans: outageSpans(d.incidents, d.now),
        lines: d.ev ? stackedPower(null, d.usage.map((p) => p[1]), d.usage.map((p) => p[2]))
          : [{ label: "House", color: "home", area: true, values: d.usage.map((p) => p[1]) }],
      });

      const known = d.days.slice(0, -1).filter((x) => x.home !== null);
      const mean = known.reduce((t, x) => t + x.home, 0) / known.length;
      fill(daysHead, 
        h("div.figure", null, num(known.length ? mean : null, 1), h("small", null, "kWh a day")),
        h("span.note", null, `This bill so far ${money(d.billing.cycle?.accrued)}`));
      if (!d.billing.cycle) daysHead.lastChild.remove();
      if (d.ev) daysHead.append(h("div.legend", null, legendOf(parts([], {}, true))));
      daysChart.set({
        labels: d.days.map((x) => dateOf(x.day, { weekday: "narrow" })),
        titles: d.days.map((x) => dateOf(x.day, { weekday: "long", month: "short", day: "numeric" })),
        unit: "kWh", format: kwh, faded: (i) => i === d.days.length - 1, stacked: true,
        bars: parts(d.days, {}, d.ev),
      });

      const last = d.last_outage;
      fill(grid, 
        h("h2", null, "Grid"),
        h("div.headline", null, h("div.figure", null, off ? "Down" : num(live?.voltage_v, 0), !off && h("small", null, "volts"))),
        h("span.note", { style: "margin-top:auto" }, last
          ? last.ended_at ? `Last outage: ${dayName(last.started_at)}, for ${span(last.ended_at - last.started_at)}` : `Out since ${clock(last.started_at)}`
          : `No outages since ${d.watching_since ? shortDay(d.watching_since) : "watching began"}`));

      const log = logEntries(d.incidents, d.switches, d.now).slice(0, 4);
      fill(events, h("h2", null, "Recent events"), log.length
        ? h("div.list", null, log.map((e) =>
          h("p", null, dot(e.tone), h("span.what", null, e.name),
            h("span", null, e.open ? "Now" : dayName(e.ts) === "Today" ? clock(e.ts) : dayName(e.ts)))))
        : h("p.empty", null, "Nothing to report. Outages, voltage problems and grid support will show here."));
    },
  };
}

// -- detail pages -----------------------------------------------------------

// Pages that show one time range share the picker, the fetch and the refresh.
function ranged(ctx, start, build) {
  let range = start;
  const view = build();
  const load = async () => {
    const data = await ctx.get(`series/${range}`);
    view.series(data, range);
  };
  ctx.controls.append(segments(RANGES, range, (value) => { range = value; load(); }, "Time range"));
  load();
  return { ...view, refresh: async () => { await load(); await view.extra?.(); } };
}
const lineBase = (d) => ({ t0: d.start, t1: d.end, t: d.t, gap: Math.max(d.bucket * 2.5, 1900), spans: outageSpans(d.incidents, d.end) });

export function power(ctx) {
  return ranged(ctx, "24h", () => {
    const chart = new LineChart("Power by source");
    const hidden = new Set();
    const legend = h("div.legend");
    const now = h("div");
    const stats = h("div");
    let data, summary;
    const sources = () => [["home", "House"], ...(ctx.summary?.ev ? [["ev", "EV"]] : []), ["grid", "Grid"], ["battery", "Battery"], ...(ctx.summary?.site.has_solar ? [["solar", "Solar"]] : [])];

    // The car is stacked on the house. With the house hidden it stands alone.
    function lines() {
      const shown = sources().filter(([key]) => !hidden.has(key));
      const plain = ([key, label]) => ({ label, color: key, area: key === "home" || key === "ev", values: data[key] });
      if (!summary?.ev) return shown.map(plain);
      const [house, car] = stackedPower(null, data.home, data.ev);
      return shown.map((source) => (source[0] === "home" ? house : source[0] === "ev" && !hidden.has("home") ? car : plain(source)));
    }

    function draw() {
      if (!data) return;
      fill(legend, ...sources().map(([key, label]) => h("button", {
        type: "button", style: `--c:var(--${key})`, "aria-pressed": String(!hidden.has(key)),
        onclick: () => { hidden.has(key) ? hidden.delete(key) : hidden.add(key); draw(); },
      }, label)));
      chart.set({
        ...lineBase(data), unit: "kW", digits: 2, floor: 0,
        lines: lines(),
      });
      const used = data.home.filter((v) => v !== null);
      const peak = Math.max(...data.home_max.filter((v) => v !== null));
      const at = data.t[data.home_max.indexOf(peak)];
      const rate = summary?.billing.rate_cents;
      fill(stats, facts([
        ["Highest", used.length ? `${kw(peak)}, ${data.end - data.start > 90000 ? dayTime(at) : clock(at)}` : "–"],
        ["Average", kw(used.length ? used.reduce((a, b) => a + b, 0) / used.length : null)],
        summary?.ev && ["Average, house only", kw(used.length ? (used.reduce((a, b) => a + b, 0) - data.ev.reduce((a, b) => a + (b || 0), 0)) / used.length : null)],
        ["Always on", kw(data.always_on)],
        rate && data.always_on ? ["Always on, per month", money(data.always_on * 730 * rate / 100)] : null,
      ]), h("p.note", { style: "margin-top:.6rem" }, "“Always on” is what the house draws at its quietest: fridges, standby, networking."));
    }
    return {
      el: h("div.page.detail", null,
        panel(null, legend, chart.el),
        h("section.panel.side", null, h("h2", null, "Right now"), now, h("h2", null, "In this range"), stats)),
      series(d) { data = d; draw(); },
      update(d) {
        summary = d;
        const live = d.live;
        fill(now, facts([
          ["House", kw(live ? live.home_kw - (live.ev_kw || 0) : null), { color: "home" }],
          d.ev && ["EV", kw(live?.ev_kw), { color: "ev" }],
          [live?.grid_kw < 0 ? "To the grid" : "From the grid", kw(live?.grid_kw), { color: "grid" }],
          [live?.battery_kw < 0 ? "Into the battery" : "From the battery", kw(live?.battery_kw), { color: "battery" }],
          d.site.has_solar && ["Solar", kw(live?.solar_kw), { color: "solar" }],
        ]));
        draw();
      },
    };
  });
}

export function battery(ctx) {
  return ranged(ctx, "24h", () => {
    const charge = new LineChart("Battery charge");
    const backup = new LineChart("Hours of backup");
    const daily = new BarChart("Energy in and out of the battery each day");
    const side = h("section.panel.side");
    const extra = async () => {
      const { days } = await ctx.get("battery");
      daily.set({
        labels: days.map((x) => dateOf(x.day, { weekday: "narrow" })),
        titles: days.map((x) => dateOf(x.day, { weekday: "long", month: "short", day: "numeric" })),
        unit: "kWh", unsigned: true, format: (v) => kwh(Math.abs(v)), empty: "Fills in as the battery is used",
        bars: [
          { label: "Charged", color: "grid", values: days.map((x) => (x.charged === null ? null : -x.charged)) },
          { label: "Delivered", color: "battery", values: days.map((x) => x.discharged) },
        ],
      });
    };
    extra();
    return {
      extra,
      el: h("div.page.detail", null,
        h("div.stack.two", null,
          panel("Charge", charge.el),
          h("div.stack.halves", null,
            panel("Backup time", h("div.legend", null, h("span", { style: "--c:var(--battery)" }, "Essentials only"), h("span", { style: "--c:var(--home)" }, "At the rate in use")), backup.el),
            panel("In and out, 14 days", h("div.legend", null, h("span", { style: "--c:var(--battery)" }, "Delivered"), h("span", { style: "--c:var(--grid)" }, "Charged")), daily.el))),
        side),
      series(d) {
        charge.set({ ...lineBase(d), unit: "%", digits: 0, floor: 0, ceil: 100, lines: [{ label: "Charge", color: "battery", area: true, values: d.soc }] });
        backup.set({ ...lineBase(d), unit: "hours", digits: 1, floor: 0, lines: [
          { label: "Essentials only", color: "battery", values: d.essential },
          { label: "At the rate in use", color: "home", values: d.backup }] });
      },
      update(d) {
        const live = d.live;
        const soc = live?.soc;
        const info = d.hardware;
        fill(side, 
          h("div.figure", { style: "font-size:4.6rem" }, num(soc, 0), h("small", null, "%")),
          h("div", { style: "font-weight:600;font-size:1.15rem" }, batteryDoing(live)),
          h(soc < 20 ? "div.level.low" : "div.level", null, h("i", { style: `width:${soc || 0}%` })),
          facts([
            ["Stored", soc === null || soc === undefined ? "–" : kwh((soc / 100) * d.capacity)],
            ["Size", d.capacity ? `${num(d.capacity, 1)} kWh` : "–"],
            ["Model", hardware(info)],
            ["Power", kw(live?.battery_kw)],
            ["Backup at this rate", span(live?.backup_h * 3600)],
            ["Backup, essentials", span(live?.essential_h * 3600)],
            ["Generator", d.generator === "DISCONNECTED" ? "Not connected" : d.generator ? "Connected" : "–"],
          ]),
          !live?.soc_exact && h("p.note", { style: "margin-top:.6rem" }, "Base sends the exact charge only during an outage. The rest of the time it is worked out from the backup hours and the battery's size."));
      },
    };
  });
}

export function grid(ctx) {
  const kinds = ["voltage_low", "voltage_high", "grid_support", "overcurrent", "no_home_power"];
  return ranged(ctx, "24h", () => {
    const chart = new LineChart("Grid voltage");
    const moves = logTable("The house has not switched to battery since this dashboard started watching.", true);
    const table = logTable("No voltage problems or grid support recorded yet.", true);
    const side = h("section.panel.side");
    let summary, data;
    const extra = async () => {
      const { incidents, switches } = await ctx.get("incidents");
      const log = logEntries(incidents, switches, Date.now() / 1000);
      moves.set(log.filter((e) => e.kind === "switch"));
      table.set(log.filter((e) => kinds.includes(e.type)));
    };
    extra();
    function facing() {
      if (!summary || !data) return;
      const low = data.v_min.filter((v) => v !== null), high = data.v_max.filter((v) => v !== null);
      const last = summary.last_outage;
      fill(side, 
        h("div.figure", { style: "font-size:4.6rem" }, num(summary.live?.voltage_v, 0), h("small", null, "volts")),
        h("h2", null, "In this range"),
        facts([
          ["Highest", low.length ? `${num(Math.max(...high), 1)} V` : "–"],
          ["Lowest", low.length ? `${num(Math.min(...low), 1)} V` : "–"],
          ["Normal band", `${num(summary.voltage_band[0], 0)}–${num(summary.voltage_band[1], 0)} V`],
          ["Grid support", String(data.incidents.filter((i) => i.type === "grid_support").length)],
        ]),
        h("h2", null, "Outages"),
        facts([
          ["Last 30 days", String(summary.outages_30d)],
          ["Most recent", last ? dayTime(last.started_at) : "None seen"],
          last && ["It lasted", incidentLength(last, summary.now)],
          ["Watching since", summary.watching_since ? shortDay(summary.watching_since) : "–"],
        ]));
    }
    return {
      extra,
      el: h("div.page.detail", null,
        h("div.stack.two", null, panel("Voltage", chart.el),
          h("div.stack.log", null, panel("Switched to battery and back", moves.el), panel("Other grid events", table.el))), side),
      series(d) {
        data = d;
        chart.set({
          ...lineBase(d), unit: "volts", digits: 1, suffix: "V", band: ctx.summary?.voltage_band,
          // The whole normal band is always in view, so a half-volt wobble looks like one.
          floor: ctx.summary?.voltage_band[0], ceil: ctx.summary?.voltage_band[1],
          lines: [{ label: "Voltage", color: "grid", values: d.volts, low: d.v_min, high: d.v_max }],
        });
        facing();
      },
      update(d) { summary = d; facing(); },
    };
  });
}

export function energy(ctx) {
  let unit = "kwh", data;
  const days = new BarChart("Energy each day for 30 days");
  const hours = new BarChart("Energy by hour today");
  const legend = h("div.legend");
  const hoursLegend = h("div.legend");
  const daysTitle = h("h2");
  const bill = h("section.panel.side");
  ctx.controls.append(segments([["kwh", "Energy"], ["cost", "Cost"]], unit, (v) => { unit = v; draw(); }, "Show"));

  function draw() {
    if (!data) return;
    const cost = unit === "cost";
    const bars = parts(data.days, ctx.summary?.site || {}, ctx.summary?.ev, cost ? "cost" : "home");
    fill(daysTitle, cost ? "Cost each day, last 30 days" : "Used each day, last 30 days", h("span.more", null, "Tap a day for its report"));
    fill(legend, legendOf(bars));
    days.set({
      labels: data.days.map((x) => dateOf(x.day)), unit: cost ? "dollars" : "kWh", format: cost ? money : kwh, stacked: true,
      titles: data.days.map((x) => dateOf(x.day, { weekday: "long", month: "short", day: "numeric" })),
      faded: (i) => i === data.days.length - 1, pick: (i) => { location.hash = `reports/day/${data.days[i].day}`; },
      bars,
    });
    const hourBars = parts(data.hours, {}, ctx.summary?.ev, cost ? "cost" : "home");
    if (hourBars.length < 2) hourBars[0].label = "Today";
    hours.set({
      labels: data.hours.map((x) => hourName(x.hour)), unit: cost ? "dollars" : "kWh", format: cost ? money : (v) => `${num(v, 2)} kWh`, fromStart: true, stacked: true,
      bars: hourBars,
      line: cost ? null : { label: "Typical", color: "battery", values: data.hours.map((x) => x.typical) },
    });
    fill(hoursLegend, legendOf(hourBars), ...(cost ? [] : [hourBars.length < 2 && h("span", { style: "--c:var(--home)" }, "Today"),
      h("span", { style: "--c:var(--battery)" }, `Typical${ctx.summary?.ev ? " house" : ""}, from ${data.typical_days} day${data.typical_days === 1 ? "" : "s"}`)]));
  }
  const refresh = async () => { data = await ctx.get("energy"); draw(); bills(); };
  // Whole days from the day the bill started. Dates compare as text.
  function carCost(since) {
    const [month, day, year] = when(since, { year: "numeric", month: "2-digit", day: "2-digit" }).match(/\d+/g);
    const first = `${year}-${month}-${day}`;
    return data.days.filter((x) => x.day >= first).reduce((t, x) => t + (x.ev_cost || 0), 0);
  }
  function bills() {
    const d = ctx.summary;
    if (!d) return;
    const { cycle, rate_cents: rate, accounts } = d.billing;
    const rows = [];
    if (cycle) {
      const elapsed = (cycle.through || d.now) - cycle.start;
      const pace = elapsed > 3 * 86400 ? (cycle.accrued / elapsed) * 30 * 86400 : null;
      rows.push(h("h2", null, "This bill"), h("div.figure", null, money(cycle.accrued)),
        facts([["Since", shortDay(cycle.start)],
          d.ev && data && ["Of that, the car", `about ${money(carCost(cycle.start))}`, { color: "ev" }],
          cycle.projected ? ["Base projects", money(cycle.projected)] : pace && ["At this pace, 30 days", money(pace)],
          rate && ["Rate, all in", `${num(rate, 1)}¢ per kWh`]]));
    }
    for (const a of accounts || []) {
      const lines = [["Plan", a.plan || "–"], a.monthly && ["Monthly", money(a.monthly)], a.last_bill ? ["Last bill", money(a.last_bill)] : null,
        a.balance > 0 && ["Owed", money(a.balance), { bad: a.past_due > 0 }], a.next_bill && ["Next bill", shortDay(a.next_bill)]];
      rows.push(h("h2", null, a.type === "energy" ? "Electricity" : "Battery membership"), facts(lines));
    }
    const mix = data?.mix;
    if (mix?.grid !== undefined) {
      rows.push(h("h2", null, "Where the last 24 hours came from"), facts([
        ["Grid", kwh(mix.grid), { color: "grid" }],
        d.site.has_solar && ["Solar", kwh(mix.solar), { color: "solar" }],
        ["Battery", kwh(mix.battery), { color: "battery" }]]));
    }
    fill(bill, ...(rows.length ? rows : [h("p.empty", null, "Base has no billing for this account.")]));
  }
  refresh();
  return {
    el: h("div.page.detail", null,
      h("div.stack.two", null, h("section.panel", null, daysTitle, legend, days.el), panel("Today by the hour", hoursLegend, hours.el)), bill),
    update: bills, refresh,
  };
}

const hourName = (hour) => new Intl.DateTimeFormat([], { hour: "numeric", timeZone: "UTC" }).format(new Date(hour * 3600000));

function logTable(empty, narrow = matchMedia("(max-width: 899px)").matches) {
  return pagedTable({
    empty,
    columns: [
      { label: "When", cell: (e) => dayTime(e.ts) },
      { label: "What", cell: (e) => h("span", null, dot(e.tone), e.name) },
      ...(narrow
        ? [{ label: "Details", wide: true, cell: (e) => (e.kind === "switch" ? [e.lasted, e.detail].filter(Boolean).join(". ") : e.lasted || e.detail) }]
        : [{ label: "How long", cell: (e) => e.lasted }, { label: "Details", wide: true, cell: (e) => h("span.note", null, e.detail) }]),
    ],
  });
}

export function events(ctx) {
  let all = [], filter = "all";
  const table = logTable("Nothing recorded. That is good news.");
  const side = h("section.panel.side");
  const show = (reset) => table.set(all.filter((e) => filter === "all" || e.kind === filter), undefined, reset);
  const car = Boolean(ctx.summary?.ev);
  ctx.controls.append(segments([["all", "Everything"], ["switch", "To battery and back"], ...(car ? [["ev", "Car"]] : []), ["warn", "Warnings"], ["info", "Notices"]], filter, (v) => { filter = v; show(true); }, "Kind"));
  const refresh = async () => {
    const { incidents, switches, ev } = await ctx.get("incidents");
    all = logEntries(incidents, switches, Date.now() / 1000, ev);
    show();
    const since = Date.now() / 1000 - 30 * 86400;
    const recent = incidents.filter((i) => (i.ended_at || Infinity) > since);
    fill(side, h("h2", null, "Last 30 days"), facts(Object.entries(INCIDENTS).filter(([type]) => car || !type.startsWith("ev_")).map(([type, [name, tone]]) =>
      [h("span", null, dot(tone), name), String(recent.filter((i) => i.type === type).length)])),
    h("p.note", { style: "margin-top:.6rem" }, `Times are accurate to the polling rate: ${ctx.summary?.polling.active ?? 60} seconds with a page open, up to ${ctx.summary?.polling.background ?? 240} otherwise.`));
  };
  refresh();
  return { el: h("div.page.detail", null, panel(null, table.el), side), refresh };
}

export function reports(ctx, period = "month", date = "") {
  let data;
  const label = h("div.period");
  const back = h("button.button", { type: "button", "aria-label": "Earlier" }, "‹");
  const next = h("button.button", { type: "button", "aria-label": "Later" }, "›");
  const go = (p, d) => { location.hash = `reports/${p}${d ? `/${d}` : ""}`; };
  back.onclick = () => data?.previous && go(period, data.previous);
  next.onclick = () => data?.next && go(period, data.next);
  ctx.controls.append(back, label, next,
    segments([["day", "Day"], ["week", "Week"], ["month", "Month"], ["year", "Year"]], period, (p) => go(p, data?.running ? "" : data?.first), "Period"));

  const car = Boolean(ctx.summary?.ev);
  const kpis = h(car ? "div.kpis.six" : "div.kpis");
  const chart = new BarChart("Energy in this period");
  const chartNote = h("h2");
  const legend = h("div.legend");
  const exports = h("section.panel.exports");
  const table = pagedTable({
    compact: true,
    empty: "No data for this period.",
    onRow: period === "day" ? null : (b) => (period === "year" ? go("month", `${b.key}-01`) : go("day", b.key)),
    columns: [
      { label: { day: "Hour", year: "Month" }[period] || "Day", cell: (b) => name(b.key, true) },
      ...(car ? [{ label: "House", num: true, cell: (b) => num(b.home - (b.ev || 0), 1) }, { label: "EV", num: true, cell: (b) => (b.ev > 0.05 ? num(b.ev, 1) : "") }]
        : [{ label: "kWh", num: true, cell: (b) => num(b.home, period === "day" ? 2 : 1) }]),
      ...(ctx.summary?.site.has_solar ? [{ label: "Solar", num: true, cell: (b) => num(b.solar, 1) }] : []),
      { label: "Cost", num: true, cell: (b) => money(b.cost) },
    ],
  });
  const name = (key, long) => period === "day" ? hourName(Number(key))
    : period === "year" ? dateOf(`${key}-01`, { month: long ? "long" : "short" })
      : dateOf(key, long || period === "week" ? { weekday: "short", month: "short", day: "numeric" } : { day: "numeric" });
  const kpi = (title, value, unit, note, bad) => h("section.panel", null, h("span.note", null, title),
    h("div.figure", bad && { style: "color:var(--alert)" }, value, unit && h("small", null, unit)), h("span.note", null, note || " "));

  const refresh = async () => {
    data = await ctx.get(`report/${period}${date ? `?date=${date}` : ""}`);
    const d = data;
    label.textContent = period === "day" ? dateOf(d.first, { weekday: "short", month: "short", day: "numeric", year: "numeric" })
      : period === "week" ? `${dateOf(d.first)} – ${dateOf(d.last)}`
        : period === "month" ? dateOf(d.first, { month: "long", year: "numeric" }) : d.first.slice(0, 4);
    back.disabled = !d.previous;
    next.disabled = !d.next;
    const best = d.buckets.reduce((a, b) => ((b.home ?? -1) > (a?.home ?? -1) ? b : a), null);
    const perDay = d.days_with_data && period !== "day" ? `${num(d.total.home / d.days_with_data, 1)} kWh a day${car ? "" : ` over ${d.days_with_data} days`}` : "";
    const change = d.change === null ? perDay : `${num(Math.abs(d.change), 0)}% ${d.change > 0 ? "more" : "less"} a day than the ${period} before`;
    fill(kpis, 
      kpi("Used", num(d.total.home, 1), "kWh", change),
      car && kpi("EV charging", num(d.total.ev, 1), "kWh", d.total.ev > 0.05 ? `${money(d.total.ev_cost)}, ${d.ev_sessions} charge${d.ev_sessions === 1 ? "" : "s"}` : "No charging"),
      kpi("Energy cost", money(d.total.cost), "", d.total.home ? `${num((d.total.cost / d.total.home) * 100, 1)}¢ per kWh` : ""),
      kpi(period === "day" ? "Busiest hour" : period === "year" ? "Highest month" : "Highest day", best?.home != null ? num(best.home, 1) : "–", "kWh", best?.home != null ? name(best.key, true) : ""),
      kpi("Outages", String(d.outages.count), "", d.outages.count ? `${span(d.outages.seconds)} in total` : "Grid stayed up while watched", d.outages.count > 0),
      kpi("Battery delivered", num(d.flows.discharged, 1), "kWh", d.support.count ? `Grid support ${d.support.count}×${car ? "" : `, ${span(d.support.seconds)}`}` : "No grid support"));
    fill(chartNote, "Energy used", h("span.more", null, d.voltage.low !== null
      ? `Voltage ${num(d.voltage.low, 0)}–${num(d.voltage.high, 0)} V, watched ${d.coverage < 0.01 ? "under 1" : num(d.coverage * 100, 0)}% of the time` : ""));
    const solar = ctx.summary?.site.has_solar;
    const bars = parts(d.buckets, ctx.summary?.site || {}, car);
    fill(legend, legendOf(bars));
    chart.set({
      labels: d.buckets.map((b) => name(b.key)), titles: d.buckets.map((b) => name(b.key, true)), unit: "kWh", format: kwh, stacked: true, fromStart: true,
      pick: period === "day" ? null : (i) => (period === "year" ? go("month", `${d.buckets[i].key}-01`) : go("day", d.buckets[i].key)),
      bars,
    });
    table.set(d.buckets.filter((b) => b.home !== null), ["Total", ...(car ? [num(d.total.home - (d.total.ev || 0), 1), num(d.total.ev, 1)] : [num(d.total.home, 1)]), ...(solar ? [num(d.total.solar, 1)] : []), money(d.total.cost)]);
    fill(exports, h("strong", null, "Download as a spreadsheet"),
      ...[["daily", "Daily totals"], ["hourly", "Hourly totals"], ["readings", "Every reading"], ["switches", "Battery switches"], ...(car ? [["ev", "Car charges"]] : []), ["incidents", "All events"]].map(([kind, text]) =>
        h("a.button", { href: `/api/export/${kind}.csv?first=${d.first}&last=${d.last}`, download: true }, text)),
      h("button.button", { type: "button", style: "margin-left:auto", onclick: () => window.print() }, "Print"));
  };
  refresh();
  return {
    el: h("div.page.report", null,
      h("div.stack.main", null, kpis, h("section.panel", null, chartNote, legend, chart.el), exports),
      panel({ day: "Hour by hour", year: "Month by month" }[period] || "Day by day", table.el)),
    refresh,
  };
}

// -- the car ----------------------------------------------------------------

export function ev(ctx) {
  let mode = "energy", span30 = "7d", data, chosen = null, busy = false;
  const bars = new BarChart("Car charging each day for 30 days");
  const line = new LineChart("Charger history");
  const title = h("h2");
  const top = h("section.panel", null, title, bars.el);
  const ranges = segments([["24h", "24 h"], ["7d", "7 days"], ["30d", "30 days"]], span30, (v) => { span30 = v; chosen = null; draw(); }, "Time range");
  const modes = segments([["energy", "Energy"], ["power", "Power"], ctx.summary.ev.temp_c != null && ["temp", "Temperature"]].filter(Boolean), mode, (v) => { mode = v; chosen = null; draw(); }, "Show");
  ctx.controls.append(ranges, modes);
  const perKwh = ctx.summary.ev.miles_per_kwh;
  const phone = matchMedia("(max-width: 899px)").matches;

  const sessions = pagedTable({
    empty: "No charges recorded yet.",
    onRow: (x) => { chosen = x; draw(); },
    columns: [
      { label: "Plugged in", cell: (x) => (x.source === "estimate" ? `${shortDay(x.started_at)}, estimate` : dayTime(x.started_at)) },
      ...(phone ? [] : [{ label: "For", cell: (x) => (x.source === "estimate" ? "–" : x.ended_at ? span(x.ended_at - x.started_at) : "Now") }]),
      { label: "Energy", num: true, cell: (x) => kwh(x.kwh) },
      ...(perKwh.length && !phone ? [{ label: "Added", num: true, cell: (x) => miles(x.kwh, perKwh) }] : []),
      { label: "Cost", num: true, cell: (x) => money(x.cost) },
    ],
  });
  const log = logTable("Nothing has happened at the charger yet.", true);
  const side = h("section.panel.side");
  const status = h("div"), orders = h("div"), problem = h("p.note", { role: "alert", style: "color:var(--alert)" }), totals = h("div");
  side.append(status, orders, problem, totals);

  async function draw() {
    if (!data) return;
    ranges.style.display = mode === "energy" && !chosen ? "none" : "";
    const chart = mode === "energy" && !chosen ? bars : line;
    if (top.lastChild !== chart.el) top.lastChild.replaceWith(chart.el);
    if (chart === bars) {
      const used = data.days.reduce((t, x) => t + x.kwh, 0), cost = data.days.reduce((t, x) => t + x.cost, 0);
      fill(title, "Energy to the car, last 30 days", h("span.more", null, `${kwh(used)}, ${money(cost)}`));
      bars.set({
        labels: data.days.map((x) => dateOf(x.day)), unit: "kWh", format: kwh,
        titles: data.days.map((x) => `${dateOf(x.day, { weekday: "long", month: "short", day: "numeric" })}, ${money(x.cost)}`),
        pick: (i) => { location.hash = `reports/day/${data.days[i].day}`; },
        bars: [{ label: "EV", color: "ev", values: data.days.map((x) => x.kwh || null) }],
        empty: "No charging in the last 30 days",
      });
      return;
    }
    const end = chosen ? chosen.ended_at || ctx.summary.now : ctx.summary.now;
    const start = chosen ? chosen.started_at - 300 : end - { "24h": 86400, "7d": 604800, "30d": 2592000 }[span30];
    const temp = mode === "temp";
    const name = temp ? "Charger temperature" : "Charging power";
    fill(title, chosen ? `${name}, ${dayTime(chosen.started_at)}` : name,
      chosen && h("button.button", { type: "button", onclick: () => { chosen = null; draw(); } }, "Show all"));
    const mine = chosen;
    const d = await ctx.get(`ev/series?start=${Math.floor(start)}&end=${Math.ceil(end + 60)}`);
    if (mine !== chosen || line.el !== top.lastChild) return;
    line.set({
      t0: d.start, t1: d.end, t: d.t, gap: Math.max(d.bucket * 2.5, 400), digits: 1, floor: temp ? undefined : 0,
      unit: temp ? "°C" : "kW", empty: chosen ? "No minute-by-minute detail for this charge" : "No charger readings in this range yet",
      lines: [{ label: temp ? "Charger" : "EV", color: "ev", area: !temp, values: temp ? d.temp : d.kw }],
    });
  }

  async function send(action, value) {
    if (busy) return;
    busy = true;
    problem.textContent = "";
    show();
    try {
      await ctx.post("ev/control", { action, value });
      refresh();
    } catch (error) {
      problem.textContent = error.message;
    }
    busy = false;
    show();
  }

  const amps = stepper("Current", 1), limit = stepper("Stop after", 5);
  const main = h("button.button.main", { type: "button" });
  const panelOrders = h("div.orders", null, main, amps.el, limit.el);

  function show() {
    const e = ctx.summary?.ev;
    if (!e) return;
    const x = e.session;
    const bad = !e.fresh || e.fault;
    fill(status,
      h(e.connected ? "div.car" : "div.car.off", null, icon("ev"),
        h("div", null, h(bad ? "div.state.bad" : "div.state", null, evDoing(e)),
          e.charging && h("div.figure", null, num(e.kw, 1), h("small", null, "kW")))),
      e.connected && x && e.limit_kwh && h("div.level", null, h("i.ev", { style: `width:${Math.min(100, (x.kwh / e.limit_kwh) * 100)}%` })),
      e.connected && x && facts([
        ["This charge", `${num(x.kwh, 1)}${e.limit_kwh ? ` of ${num(e.limit_kwh, 0)}` : ""} kWh`],
        ["Cost so far", money(x.cost)],
        perKwh.length ? ["Range added", `about ${miles(x.kwh, perKwh)}`] : null,
        ["Plugged in", `${span(ctx.summary.now - x.started_at)} ago`]]));

    if (!e.control) fill(orders);
    else if (!e.connected) fill(orders, h("p.note", { style: "padding:.4rem 0" }, `${e.actions.length > 1 ? "Pause, current and limit controls appear" : "A pause button appears"} when a car is plugged in.`));
    else {
      if (panelOrders.parentNode !== orders) fill(orders, panelOrders);
      main.textContent = busy ? "Asking the charger" : e.paused_for_battery ? "Charge anyway" : e.paused ? "Resume charging" : "Pause charging";
      main.disabled = busy;
      amps.el.hidden = !e.actions.includes("current");
      limit.el.hidden = !e.actions.includes("limit");
      main.onclick = () => send(e.paused ? "resume" : "pause");
      const top24 = e.max_amps || 6;
      amps.set({ now: e.override_amps || top24, low: 6, high: top24, text: (v) => `${v} A`, commit: (v) => send("current", v) });
      limit.set({ now: e.limit_kwh || 0, low: 0, high: 150, text: (v) => (v ? `${v} kWh` : "No limit"), commit: (v) => (v ? send("limit", v) : send("clear_limit")) });
    }

    if (!data) return;
    const info = data.info || {};
    const price = data.month.kwh ? data.month.cost / data.month.kwh : null;
    fill(totals, h("h2", null, "This month"), facts([
      ["Energy", kwh(data.month.kwh)], ["Cost", money(data.month.cost)],
      price && perKwh.length ? ["Per mile", [...new Set([price / perKwh.at(-1), price / perKwh[0]].map((v) => num(v * 100, 1)))].join("–") + "¢"] : null,
      data.share !== null && ["Share of the home, 30 days", `${num(data.share * 100, 0)}%`]]),
    h("h2", null, "Charger"), facts([
      ["Model", e.model],
      data.lifetime_kwh != null && ["All time", kwh(data.lifetime_kwh)],
      e.temp_c != null && ["Temperature", `${num(e.temp_c, 0)} °C`],
      e.max_amps && ["Set to", `${e.max_amps} A at most`],
      info.ground_faults > 0 && ["No-ground faults logged", String(info.ground_faults), { bad: true }],
      info.gfci_trips > 0 && ["GFCI trips logged", String(info.gfci_trips), { bad: true }],
      info.gfci_check === false && ["GFCI self-test", "Turned off", { bad: true }]]));
  }

  const refresh = async () => {
    data = await ctx.get("ev");
    sessions.set(data.sessions);
    const { incidents } = await ctx.get("incidents");
    const faults = logEntries(incidents.filter((i) => i.type.startsWith("ev_")), [], Date.now() / 1000);
    log.set([...evEntries(data.events), ...faults].sort((a, b) => b.ts - a.ts));
    show();
    await draw();
  };
  refresh();
  return {
    el: h("div.page.detail", null, h("div.stack.two", null, top, h("div.stack.log", null, panel("Charges", sessions.el), panel("Charger events", log.el))), side),
    update: show, refresh,
  };
}

const SOURCES = { live: ["Battery and power", "Charge, power, voltage"], usage: ["Hourly usage", "Energy, cost, grid support"], details: ["Account and history", "Daily totals, bill, hardware"],
  charger: ["Car charger", ""] };

export function system(ctx, tab) {
  const settings = tab === "settings";
  ctx.controls.append(segments([["", "Status"], ["settings", "Settings"]], settings ? "settings" : "",
    (v) => { location.hash = v ? `system/${v}` : "system"; }, "Section"));
  return settings ? settingsTab(ctx) : statusTab(ctx);
}

function statusTab(ctx) {
  const feeds = h("section.panel.side"), car = h("section.panel.side"), box = h("section.panel.side"), store = h("section.panel.side");
  let data;
  function draw() {
    const d = ctx.summary;
    if (!d || !data) return;
    fill(feeds, h("h2", null, "Where the data comes from"),
      ...Object.entries(SOURCES).filter(([key]) => d.health.sources[key]).map(([key, [title, what]]) => {
        const src = d.health.sources[key];
        return h("div", { style: "padding:.8rem 0;border-top:1px solid var(--rule)" },
          h("strong", null, dot(src.error ? "alert" : src.ok_at ? "good" : ""), title),
          h("div.note", null, key === "charger" && d.ev ? `${d.ev.model}, ${d.ev.cloud ? "over the internet" : "on this network"}` : what),
          h("div", { style: src.error ? "color:var(--alert)" : "" }, src.error || (src.ok_at ? `Updated ${ago(d.now - src.ok_at)}` : "Waiting for the first answer"),
            h("span.note", null, `, checked every ${src.every < 60 ? `${src.every} seconds` : span(src.every)}`)));
      }),
      d.sign_in && h("a.button.save", { href: "#signin" }, d.sign_in === "ended" ? "Sign in to Base again" : "Sign in to Base"),
      h("p.note", { style: "margin-top:auto" }, "This dashboard only reads from Base. It has no way to control the battery. During an outage it needs your internet connection to stay up to date."));
    const e = d.ev, charger = data.ev || {};
    if (e) {
      fill(car, h("h2", null, "Car charger"), facts([["Right now", evDoing(e)], ["Model", e.model], e.address && ["Address", e.address],
        ["Firmware", [charger.wifi_firmware, charger.firmware].filter(Boolean).join(", ") || "–"],
        charger.wifi_dbm && ["Wi-Fi signal", `${num(charger.wifi_dbm, 0)} dBm`],
        e.control && ["Pause on battery", e.pause_on_battery ? "On" : "Off"]]));
    }
    const { info, device } = data;
    const wifi = (info.wifi_networks || []).find((n) => n.ssid === device.wifi?.ssid) || {};
    fill(box, h("h2", null, "Battery hardware"), facts([
      ["Model", hardware(info)], ["Size", d.capacity ? `${num(d.capacity, 1)} kWh` : "–"], ["Part", info.sku || "–"],
      ["Wi-Fi network", device.wifi?.ssid || "–"],
      ["Wi-Fi", { CONNECTED: "Connected", NOT_CONNECTED: "Not connected, using cellular", CONNECTING: "Connecting", UNAVAILABLE: "Not available" }[device.wifi?.status] || "–"],
      ["Wi-Fi signal", wifi.signal ? `${num(wifi.signal, 0)}%` : "–"],
      ["Generator", device.generator === "DISCONNECTED" ? "Not connected" : device.generator ? "Connected" : "–"],
      ["Solar", info.has_solar ? "Yes" : "None"],
      ["Next service visit", info.service_visit ? dayTime(info.service_visit) : "None planned"]]));
    fill(store, h("h2", null, "This dashboard"), facts([
      ["Version", d.health.version], ["Recording since", data.first ? dayTime(data.first) : "–"],
      ["Readings stored", num(data.readings, 0)], ["Days of history", num(data.days_kept, 0)],
      ["Watched, last 7 days", `${num(data.coverage_7d * 100, 1)}%`], ["Database", `${num(data.db_bytes / 1048576, 1)} MB`],
      ["Minute detail kept", `${data.retention} days`], ["Time zone", info.timezone || "–"]]));
  }
  const refresh = async () => { data = await ctx.get("system"); draw(); };
  refresh();
  return { el: h("div.page.system", null, feeds, ctx.summary?.ev ? h("div.stack.feeds", null, box, car) : box, store), update: draw, refresh };
}

// -- settings -----------------------------------------------------------------

let labels = 0;

// A switch with its name beside it. The change is shown once it has been saved.
function toggleRow(text, save, plain) {
  const id = `toggle-${++labels}`;
  const button = h(plain ? "button.switch.plain" : "button.switch", { type: "button", role: "switch", "aria-labelledby": id, "aria-checked": "false" }, h("i"));
  button.addEventListener("click", () => save(button.getAttribute("aria-checked") !== "true"));
  return {
    el: h("div.setting", null, h("strong", { id }, text), button),
    set(on, disabled) { button.setAttribute("aria-checked", String(Boolean(on))); button.disabled = Boolean(disabled); },
  };
}

// A labelled box. A secret one never shows what is saved, only that something is.
function field(text, { hint = "", secret, remove } = {}) {
  const id = `field-${++labels}`;
  const input = h("input", { id, type: secret ? "password" : "text", placeholder: hint, maxlength: 200,
    autocomplete: secret ? "new-password" : "off", autocapitalize: "none", spellcheck: "false" });
  const clear = remove && h("button.button", { type: "button", hidden: true, "aria-label": `Remove the saved ${text.toLowerCase()}` }, "Remove");
  if (clear) clear.addEventListener("click", remove);
  const label = h("label", { for: id }, text);
  return {
    el: h("div.field", null, label, input, clear), input,
    ask(name, example) { label.textContent = name; hint = example; if (!secret) input.placeholder = hint; },
    set(value, locked, saved) {
      input.value = value;
      input.disabled = locked;
      if (secret) input.placeholder = saved ? "Saved" : hint;
      if (clear) clear.hidden = !saved || locked;
    },
  };
}

// A labelled list to choose one thing from.
function choice(text) {
  const id = `field-${++labels}`, input = h("select", { id });
  return {
    el: h("div.field", null, h("label", { for: id }, text), input), input,
    offer(options) { if (!input.length) input.append(...options.map(([value, name]) => h("option", { value }, name))); },
  };
}

// Shared by the panels that are saved to the server: one message line, one form
// that is not overwritten while someone is typing in it.
function settingsForm(ctx, path, collect, show) {
  const message = h("p", { role: "status" });
  const save = h("button.button.save", { type: "submit" }, "Save");
  const el = h("form.form", { autocomplete: "off" });
  let dirty = false, busy = false;
  const say = (text, bad) => { message.textContent = text; message.className = bad ? "bad" : "note"; };
  async function send(changes, to = path, done = "Saved") {
    if (busy) return;
    busy = true;
    save.disabled = true;
    say("Working on it");
    try {
      const answer = await ctx.post(to, changes);
      dirty = busy = false;
      await show();
      say(answer.error ? `Saved, but: ${answer.error}` : done, Boolean(answer.error));
    } catch (error) {
      say(error.message, true);
    }
    busy = false;
    save.disabled = false;
  }
  el.addEventListener("input", () => { dirty = true; say("Not saved yet"); });
  el.addEventListener("submit", (event) => { event.preventDefault(); send(collect()); });
  return { el, message, save, send, get dirty() { return dirty || busy; } };
}

function settingsTab(ctx) {
  const pace = h("section.panel.side");
  let saved;
  const load = async () => { saved = await ctx.get("settings"); draw(); };

  // Car charger
  const isLocked = (part, name) => saved[part].locked.includes(name);
  const carForm = settingsForm(ctx, "settings/ev", () => carValues(), load);
  // Which of these a model needs, and what it calls them, comes from the server.
  const model = choice("Car charger model"), about = h("p.note");
  const address = field("Address"), username = field("User name"), serial = field("Serial number");
  const password = field("Password", { secret: true, remove: () => carForm.send({ password: "" }) });
  const login = { address, username, password, serial };
  const perKwh = field("Miles per kWh", { hint: "Optional, such as 2.5, 3.5" });
  const perKwhNote = h("p.note", { id: "per-kwh-note" }, "For rough miles added and cost per mile. Enter one number, or a low and a high if different cars charge here. Blank hides both.");
  perKwh.input.setAttribute("aria-describedby", "per-kwh-note");
  const carFields = { ...login, miles_per_kwh: perKwh };
  const chosen = () => saved.ev.models.find((m) => m.id === model.input.value);
  const carValues = (more) => {
    const values = isLocked("ev", "model") ? {} : { model: chosen().id };
    for (const [name, box] of Object.entries(carFields)) {
      if (login[name] && !chosen().boxes[name]) continue;
      if (!isLocked("ev", name) && (name !== "password" || box.input.value)) values[name] = box.input.value;
    }
    return { ...values, ...more };
  };
  // Another model starts empty: what was typed or saved belongs to the last one.
  function showModel() {
    const m = chosen(), same = m.id === saved.ev.model;
    for (const [name, box] of Object.entries(login)) {
      const want = m.boxes[name];
      box.el.hidden = !want;
      if (!want) continue;
      box.ask(want.label, want.hint);
      box.set(same && name !== "password" ? saved.ev[name] : "", isLocked("ev", name), same && saved.ev.has_password);
    }
    fill(about, !m.tested && h("strong", null, "Untested. "),
      !m.tested && `${m.untested} Please report how it goes. `, m.note);
    orders.hidden = !m.controls.length;
    watching.hidden = !orders.hidden;
    fill(controlNote, m.controls.includes("current") ? "Lets anyone on your network pause the car, lower its current and set a limit here."
      : "Lets anyone on your network pause and resume the car here.",
      !m.tested && h("strong", null, " Not tried on a real one yet."),
      !m.tested && " After a pause, check that charging really stopped, and that it starts again. The dashboard tries to end a pause once the car is unplugged, but only while it is running.");
  }
  model.input.addEventListener("change", () => showModel());
  const carOn = toggleRow("Car charger support", (on) => carForm.send(carValues({ enabled: on })));
  const control = toggleRow("Control buttons", (on) => carForm.send(carValues({ allow_control: on })));
  const pause = toggleRow("Pause charging when on battery", (on) => carForm.send({ on }, "ev/pause-on-battery"));
  const pauseNote = h("p.note"), controlNote = h("p.note");
  const orders = h("div.form", null, control.el, controlNote, pause.el, pauseNote);
  const watching = h("p.note", null, "The dashboard only watches this model. It cannot pause the car, by hand or in an outage.");
  fill(carForm.el, h("h2", null, "Car charger"), carOn.el,
    h("p.note", null, "Adds the EV page and shows the car apart from the house everywhere."),
    model.el, about, address.el, username.el, password.el, serial.el, perKwh.el, perKwhNote,
    h("div.saving", null, carForm.save, carForm.message), orders, watching);

  // IFTTT
  const newsForm = settingsForm(ctx, "settings/ifttt", () => newsValues(), load);
  const key = field("Webhooks key", { hint: "From IFTTT", secret: true, remove: () => newsForm.send({ key: "" }) });
  const newsValues = (more) => ({ ...(key.input.value && !isLocked("ifttt", "key") ? { key: key.input.value } : {}), ...more });
  const newsOn = toggleRow("Tell IFTTT", (on) => newsForm.send(newsValues({ enabled: on })), true);
  const testers = [["battery", "Test on battery"], ["grid", "Test on grid"]].map(([event, text]) => {
    const button = h("button.button", { type: "button" }, text);
    button.addEventListener("click", () => newsForm.send({ event }, "ifttt/test", "Sent. Your Applets for it should run now"));
    return button;
  });
  const lastSent = h("div"), newsNote = h("p.note");
  const link = (href, text) => h("a.link", { href, target: "_blank", rel: "noreferrer" }, text);
  fill(newsForm.el, h("h2", null, "IFTTT"), newsOn.el,
    h("p.note", null, "Sets off your IFTTT Applets when the house goes on battery and when the grid is back."),
    key.el, h("div.saving", null, newsForm.save, newsForm.message),
    h("p.note", null, "To get the key, connect ", link("https://ifttt.com/maker_webhooks", "Webhooks"), " on IFTTT and open its Documentation. It is the part after /key/, but you can paste the whole address. Then make Applets that start with \u201cReceive a web request\u201d and use these event names:"),
    facts([["On battery", "base_on_battery"], ["Back on grid", "base_on_grid"]]),
    h("div.testers", null, testers), h("p.note", null, "A test runs whatever your Applets do."),
    lastSent, newsNote);

  // Telegram
  const phoneForm = settingsForm(ctx, "settings/telegram", () => phoneValues(), load);
  const token = field("Bot token", { hint: "From BotFather", secret: true, remove: () => phoneForm.send({ token: "" }) });
  const chat = field("Chat ID", { hint: "Such as 123456789" });
  const phoneValues = (more) => ({ ...(token.input.value && !isLocked("telegram", "token") ? { token: token.input.value } : {}),
    ...(isLocked("telegram", "chat_id") ? {} : { chat_id: chat.input.value }), ...more });
  const phoneOn = toggleRow("Message me on Telegram", (on) => phoneForm.send(phoneValues({ enabled: on })), true);
  const phoneTest = h("button.button", { type: "button" }, "Send a test");
  phoneTest.addEventListener("click", () => phoneForm.send({ event: "battery" }, "telegram/test", "Sent. Look at your phone"));
  const phoneLast = h("div");
  fill(phoneForm.el, h("h2", null, "Telegram"), phoneOn.el,
    h("p.note", null, "When the house goes on battery, when the charge falls to 30% and 15% in an outage, when the grid is back, and when the dashboard can no longer see the battery."),
    token.el, chat.el, h("div.saving", null, phoneForm.save, phoneForm.message),
    h("p.note", null, "Make a bot with ", link("https://t.me/BotFather", "BotFather"), " and send it any message, as a bot cannot write first. The Configuration guide says how to find your chat ID."),
    h("div.testers", null, phoneTest), phoneLast);

  const slow = h("button.switch.plain", { type: "button", role: "switch", "aria-labelledby": "slow-label" }, h("i"));
  slow.addEventListener("click", async () => { await ctx.slow.set(!ctx.slow.get()); drawPace(); });
  const active = stepper("Active", 30), background = stepper("Background", 30);
  const paceTrouble = h("p", { role: "alert", style: "color:var(--alert)" });
  async function setRates(rates) {
    const { active, background } = ctx.summary.polling;
    paceTrouble.textContent = "";
    try {
      await ctx.post("polling", { active, background, ...rates });
    } catch (error) {
      paceTrouble.textContent = error.message;
    }
    drawPace();
  }
  const WHY = { watched: "someone is watching", background: "running in the background", outage: "because of an outage" };
  const pacePanel = [
    h("h2", null, "Polling rate"),
    h("div.setting", null, h("strong", { id: "slow-label" }, "Slow mode on this device"), slow),
    h("p.note", null, "Lowers the polling rate to the background rate for long-term monitoring, such as on a wall tablet. This device remembers it."),
    h("div.orders", null, active.el, background.el), paceTrouble,
  ];
  const paceNow = h("div"), paceNote = h("div.explain");
  fill(pace, ...pacePanel, paceNow, paceNote);
  function drawPace() {
    const p = ctx.summary.polling;
    slow.setAttribute("aria-checked", String(ctx.slow.get()));
    const text = (v) => `${v}s`;
    active.set({ now: p.active, low: p.fastest, high: p.slowest, text, disabled: p.fixed, commit: (v) => setRates({ active: v }) });
    // Background is never the faster one, so lowering it past Active takes that along.
    background.set({ now: p.background, low: p.fastest, high: p.slowest, text, disabled: p.fixed, commit: (v) => setRates({ background: v, active: Math.min(v, p.active) }) });
    fill(paceNow, facts([["Right now", `${p.rate}s, ${WHY[p.reason]}`]]));
    const now = `${p.rate} seconds`;
    fill(paceNote,
      p.fixed && h("p.note", null, "These rates are set in the compose file. Change them there."),
      h("h3", null, "Automations wait for this too"),
      h("p", null, "The dashboard only learns about an outage when it next asks Base. So pausing the car and telling IFTTT can each take up to one full polling interval to start. ",
        h("strong", null, `Right now that is up to ${now}.`)),
      p.background !== p.active && h("p", null, `With no page open, or only pages in slow mode, it is up to ${p.background} seconds. While someone is watching, and once an outage is noticed, it is up to ${p.active}.`),
      p.background > p.fastest ? h("p", null, h("strong", null, "For faster automations, lower Background."), ` It is the rate in use most of the time. The lowest is ${p.fastest} seconds.`)
        : h("p", null, "This is as fast as it goes."),
      h("p.note", null, "Base can take a little longer to report an outage itself, and that comes on top. An outage shorter than the interval may be missed. Lower rates also mean more requests to Base, so go only as low as you need."));
  }
  const theme = segments([["auto", "Match device"], ["light", "Light"], ["dark", "Dark"]], ctx.theme.get(), ctx.theme.set, "Appearance");
  const looks = h("section.panel.side", null, h("h2", null, "Appearance"), theme, h("p.note", null, "On this device only."));

  function draw() {
    const d = ctx.summary;
    if (!d) return;
    drawPace();
    if (!saved) return;
    const e = saved.ev, n = saved.ifttt, t = saved.telegram;
    model.offer(e.models.map((m) => [m.id, m.tested ? m.name : `${m.name} (untested)`]));
    model.input.disabled = isLocked("ev", "model");
    if (!carForm.dirty) {
      model.input.value = e.model;
      showModel();
      perKwh.set(e.miles_per_kwh, isLocked("ev", "miles_per_kwh"));
    }
    carOn.set(e.enabled, isLocked("ev", "enabled"));
    control.set(e.allow_control, isLocked("ev", "allow_control"));
    pause.set(e.pause_on_battery && e.allow_control, !e.enabled || !e.allow_control);
    fill(pauseNote, d.ev?.paused_for_battery ? h("strong.bad", null, "Paused now: the house is on battery.")
      : !e.enabled || !e.allow_control ? "Turn on the charger and its control buttons to use this."
        : "Keeps the battery for the house. The car starts again once the grid has been back for 2 minutes. Grid support does not count.");
    if (!newsForm.dirty) key.set("", isLocked("ifttt", "key"), n.has_key);
    newsOn.set(n.enabled, isLocked("ifttt", "enabled"));
    testers.forEach((b) => { b.disabled = !n.has_key; });
    const last = n.last, what = last && `${last.event === "battery" ? "On battery" : "Back on grid"}${last.test ? ", test" : ""}`;
    fill(lastSent, facts([["Last message", last ? `${what}, ${dayTime(last.ts)}` : "None yet"], last?.error && ["It failed", last.error, { bad: true }]]));
    if (!phoneForm.dirty) {
      token.set("", isLocked("telegram", "token"), t.has_token);
      chat.set(t.chat_id, isLocked("telegram", "chat_id"));
    }
    phoneOn.set(t.enabled, isLocked("telegram", "enabled"));
    phoneTest.disabled = !t.has_token || !t.chat_id;
    const told = t.last && `${{ battery: "On battery", low: "Low battery", grid: "Back on grid", blind: "Cannot see the battery", seeing: "Sees the battery again" }[t.last.event]}${t.last.test ? ", test" : ""}`;
    fill(phoneLast, facts([["Last message", t.last ? `${told}, ${dayTime(t.last.ts)}` : "None yet"], t.last?.error && ["It failed", t.last.error, { bad: true }]]));
    newsNote.textContent = `Needs your internet during the outage. "On battery" can take up to one polling interval, ${d.polling.background} seconds in the background. "Back on grid" also waits until it has held for 2 minutes.`;
  }
  load();
  if (ctx.summary) drawPace();
  return {
    el: h("div.page.system", null, h("section.panel.side", null, carForm.el), h("section.panel.side", null, newsForm.el, phoneForm.el), h("div.stack.feeds", null, pace, looks)),
    update: draw, refresh: load,
  };
}
