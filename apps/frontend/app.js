const state = {
  rate: null,
  history: null,
  readiness: null,
  years: 5,
};

const rateEl = document.querySelector("#rate");
const statusEl = document.querySelector("#status");
const deltaEl = document.querySelector("#delta");
const eyebrowEl = document.querySelector("#eyebrow");
const retryEl = document.querySelector("#retry");
const chartEl = document.querySelector("#chart");
const changesEl = document.querySelector("#changes");
const windowNoteEl = document.querySelector("#window-note");
const quotesEl = document.querySelector("#quotes");

retryEl.addEventListener("click", load);
document.querySelector(".range").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-years]");
  if (!button) return;
  state.years = Number(button.dataset.years);
  for (const item of document.querySelectorAll(".range button")) {
    const selected = item === button;
    item.classList.toggle("is-selected", selected);
    item.setAttribute("aria-pressed", selected ? "true" : "false");
  }
  render();
});

load();

async function load() {
  retryEl.hidden = true;
  statusEl.textContent = "Loading the latest policy rate…";
  try {
    const [rate, history, readiness] = await Promise.all([
      fetchJSON("/api/v1/rate"),
      fetchJSON("/api/v1/history"),
      fetchJSON("/api/v1/readiness").catch(() => null),
    ]);
    state.rate = rate;
    state.history = history;
    state.readiness = readiness;
    render();
  } catch (error) {
    state.rate = null;
    state.history = null;
    state.readiness = null;
    rateEl.textContent = "—";
    deltaEl.textContent = "";
    statusEl.textContent = "The Bank of Canada series could not be loaded.";
    retryEl.hidden = false;
    chartEl.innerHTML = '<p class="chart-empty">History is unavailable.</p>';
    quotesEl.innerHTML = '<p class="note">Related figures are unavailable.</p>';
    changesEl.innerHTML = '<tr><td colspan="3">No data.</td></tr>';
    windowNoteEl.textContent = "";
    console.error(error);
  }
}

async function fetchJSON(path) {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) {
    throw new Error(`${path} returned ${response.status}`);
  }
  return response.json();
}

function render() {
  const rate = state.rate;
  const history = state.history;
  if (!rate || !history) return;

  eyebrowEl.textContent = rate.label;
  rateEl.textContent = formatPercent(rate.current.rate);
  document.title = `${formatPercent(rate.current.rate)} · Rateboard`;
  statusEl.textContent = statusLine(rate);
  deltaEl.textContent = deltaLine(rate);
  document.querySelector("#terms").href = rate.terms_url;
  document.querySelector("#source").href = rate.source_url;
  renderContext(rate);

  const points = seriesForRange(history.points, state.years);
  renderChart(points);
  renderTable(points);
  const rangeLabel = state.years === 1 ? "year" : `${state.years} years`;
  windowNoteEl.textContent =
    `Changes in the last ${rangeLabel}. The line starts at the rate already in effect, which is not always a decision date.`;
}

function renderContext(rate) {
  const byKey = Object.fromEntries((rate.quotes || []).map((quote) => [quote.key, quote]));
  const cards = [
    announcementCard(rate.next_announcement, state.readiness),
    percentCard("CORRA", byKey.corra, "Overnight collateral funding"),
    bondCard(byKey),
    percentCard("Prime rate", byKey.prime, "Chartered bank prime lending rate"),
    percentCard("5-year mortgage", byKey.mortgage_5y, "Posted conventional rate"),
    fxCard(byKey.usd_cad),
    cpiCard(rate.cpi),
  ].filter(Boolean);
  quotesEl.innerHTML = cards.join("") || '<p class="note">Related figures are unavailable.</p>';
}

function announcementCard(announcement, readiness) {
  if (!announcement) return "";
  const report = announcement.with_monetary_policy_report
    ? "With the Monetary Policy Report. "
    : "";
  return card(
    "Next announcement",
    formatDate(announcement.date),
    `${report}9:45 a.m. Eastern Time. ${readinessLine(readiness)}`.trim(),
  );
}

function readinessLine(readiness) {
  if (!readiness) return "";
  const minutes = readiness.minutes_after_publication;
  if (minutes !== null && minutes !== undefined) {
    if (minutes === 0) return "The new rate was observed at publication.";
    const when = minutes > 0 ? "after" : "before";
    return `The new rate was observed ${Math.abs(minutes)} minutes ${when} publication.`;
  }
  if (readiness.ahead_of_publication) {
    return readiness.ready
      ? "Feed, cache, and contract are ready for this announcement."
      : "Not ready for this announcement.";
  }
  if (!readiness.ready) return "Waiting for the new rate.";
  return "";
}

function percentCard(title, quote, note) {
  if (!quote) return "";
  return card(title, formatPercent(quote.value), `${note}. ${asOf(quote.date)}`);
}

function fxCard(quote) {
  if (!quote) return "";
  return card(
    "Canadian dollar",
    Number(quote.value).toFixed(4),
    `Canadian dollars per US dollar. ${asOf(quote.date)}`,
  );
}

function bondCard(byKey) {
  const bonds = [byKey.bond_2y, byKey.bond_5y, byKey.bond_10y].filter(Boolean);
  if (bonds.length === 0) return "";
  const lines = bonds
    .map((quote) => `<li><span>${quote.label}</span><span>${formatPercent(quote.value)}</span></li>`)
    .join("");
  const dates = bonds.map((quote) => quote.date);
  return `<article class="quote">
      <h3>Government of Canada bonds</h3>
      <ul class="lines">${lines}</ul>
      <p class="meta">Benchmark yields. ${asOf(dates.sort().at(-1))}</p>
    </article>`;
}

function cpiCard(cpi) {
  if (!cpi) return "";
  const change = cpiChange(cpi.change_12m);
  const movement = change ? `${change} ` : "";
  return card(
    "Consumer price index",
    Number(cpi.value).toFixed(1),
    `${movement}All-items, 2002 = 100. ${formatMonth(cpi.date)}.`,
  );
}

function cpiChange(value) {
  if (value === null || value === undefined) return "";
  const amount = Math.abs(value).toFixed(1);
  if (Number(value) === 0) return "Unchanged from a year earlier.";
  const direction = value > 0 ? "Up" : "Down";
  return `${direction} ${amount}% from a year earlier.`;
}

function card(title, value, meta) {
  return `<article class="quote">
      <h3>${title}</h3>
      <p class="value">${value}</p>
      <p class="meta">${meta}</p>
    </article>`;
}

function asOf(iso) {
  return `As of ${formatDate(iso)}.`;
}

function statusLine(rate) {
  const published = `Published ${formatDate(rate.current.date)}`;
  return rate.stale ? `${published}. Showing the last saved snapshot.` : published;
}

function deltaLine(rate) {
  if (rate.change === null || rate.change === undefined || !rate.previous) {
    return `In effect since ${formatDate(rate.in_effect_since)}, the start of the displayed window.`;
  }
  const amount = Math.abs(roundRate(rate.change)).toFixed(2);
  const direction = rate.change > 0 ? "Up" : "Down";
  const movement = rate.change === 0 ? "Unchanged" : `${direction} ${amount} percentage points`;
  return `${movement} from ${formatPercent(rate.previous.rate)}. Current rate in effect since ${formatDate(rate.in_effect_since)}.`;
}

function seriesForRange(points, years) {
  const cutoff = new Date();
  cutoff.setUTCFullYear(cutoff.getUTCFullYear() - years);
  const cutoffISO = cutoff.toISOString().slice(0, 10);
  let prior = null;
  const inRange = [];
  for (const point of points) {
    if (point.date < cutoffISO) prior = point;
    else inRange.push(point);
  }
  if (prior) {
    inRange.unshift({ date: cutoffISO, rate: prior.rate, kind: "window_start" });
  }
  return inRange;
}

function renderChart(points) {
  if (points.length === 0) {
    chartEl.innerHTML = '<p class="chart-empty">No observations in this range.</p>';
    return;
  }

  const today = new Date().toISOString().slice(0, 10);
  const steps = [];
  for (let index = 0; index < points.length; index += 1) {
    const nextDate = index + 1 < points.length ? points[index + 1].date : today;
    steps.push({ date: points[index].date, rate: points[index].rate });
    steps.push({ date: nextDate, rate: points[index].rate });
  }

  const times = steps.map((step) => Date.parse(`${step.date}T00:00:00Z`));
  const rates = points.map((point) => point.rate);
  const minTime = Math.min(...times);
  const maxTime = Math.max(...times);
  const minRate = Math.min(...rates);
  const maxRate = Math.max(...rates);
  const span = Math.max(maxRate - minRate, 0.5);
  const step = span <= 1.5 ? 0.25 : span <= 3 ? 0.5 : 1;
  const yMin = Math.floor((minRate - 0.25) / step) * step;
  const yMax = Math.ceil((maxRate + 0.25) / step) * step;

  const width = 880;
  const height = 280;
  const pad = { top: 16, right: 16, bottom: 32, left: 48 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const xFor = (iso) => {
    const t = Date.parse(`${iso}T00:00:00Z`);
    if (maxTime === minTime) return pad.left;
    return pad.left + ((t - minTime) / (maxTime - minTime)) * innerW;
  };
  const yFor = (rate) => {
    if (yMax === yMin) return pad.top + innerH / 2;
    return pad.top + ((yMax - rate) / (yMax - yMin)) * innerH;
  };

  const line = steps
    .map((stepPoint, index) => `${index === 0 ? "M" : "L"} ${xFor(stepPoint.date).toFixed(1)} ${yFor(stepPoint.rate).toFixed(1)}`)
    .join(" ");

  const grid = [];
  for (let tick = yMin; tick <= yMax + 0.001; tick += step) {
    const y = yFor(tick);
    grid.push(
      `<line class="chart-grid" x1="${pad.left}" y1="${y.toFixed(1)}" x2="${width - pad.right}" y2="${y.toFixed(1)}"></line>`,
      `<text class="chart-label" x="${pad.left - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end">${tick.toFixed(2)}</text>`,
    );
  }
  grid.push(
    `<text class="chart-label" x="${pad.left}" y="${height - 8}">${formatDate(points[0].date)}</text>`,
    `<text class="chart-label" x="${width - pad.right}" y="${height - 8}" text-anchor="end">${formatDate(today)}</text>`,
  );

  const label = `Policy rate from ${formatPercent(points[0].rate)} to ${formatPercent(points[points.length - 1].rate)}`;
  chartEl.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${label}">
      ${grid.join("")}
      <path class="chart-line" d="${line}"></path>
    </svg>`;
}

function renderTable(points) {
  const changes = points.filter((point) => point.kind === "change").slice().reverse();
  if (changes.length === 0) {
    changesEl.innerHTML = '<tr><td colspan="3">No rate changes in this window.</td></tr>';
    return;
  }
  changesEl.innerHTML = changes
    .map((point) => {
      const previous = previousPoint(points, point);
      const change = previous ? roundRate(point.rate - previous.rate) : null;
      const changeText = change === null ? "—" : signed(change);
      return `<tr>
        <th scope="row">${formatDate(point.date)}</th>
        <td>${formatPercent(point.rate)}</td>
        <td>${changeText}</td>
      </tr>`;
    })
    .join("");
}

function previousPoint(points, point) {
  const index = points.indexOf(point);
  return index > 0 ? points[index - 1] : null;
}

function formatPercent(value) {
  return `${roundRate(value).toFixed(2)}%`;
}

function signed(value) {
  const text = roundRate(value).toFixed(2);
  return value > 0 ? `+${text}` : text;
}

function roundRate(value) {
  return Math.round(Number(value) * 10000) / 10000;
}

function formatMonth(iso) {
  const [year, month] = iso.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, 1)).toLocaleDateString("en-CA", {
    year: "numeric",
    month: "long",
    timeZone: "UTC",
  });
}

function formatDate(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-CA", {
    year: "numeric",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}
