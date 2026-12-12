const state = {
  rate: null,
  history: null,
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
    const [rate, history] = await Promise.all([
      fetchJSON("/api/v1/rate"),
      fetchJSON("/api/v1/history"),
    ]);
    state.rate = rate;
    state.history = history;
    render();
  } catch (error) {
    state.rate = null;
    state.history = null;
    rateEl.textContent = "—";
    deltaEl.textContent = "";
    statusEl.textContent = "The Bank of Canada series could not be loaded.";
    retryEl.hidden = false;
    chartEl.innerHTML = '<p class="chart-empty">History is unavailable.</p>';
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

  const points = seriesForRange(history.points, state.years);
  renderChart(points);
  renderTable(points);
  const rangeLabel = state.years === 1 ? "year" : `${state.years} years`;
  windowNoteEl.textContent =
    `Changes in the last ${rangeLabel}. The line starts at the rate already in effect, which is not always a decision date.`;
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

function formatDate(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-CA", {
    year: "numeric",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}
