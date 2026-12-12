const cards = [
  {
    title: "Availability",
    note: "Target reachable now",
    query: 'min(up{job="rateboard-backend"})',
    format: (value) => (value >= 1 ? "Up" : "Down"),
    tone: (value) => (value >= 1 ? "good" : "bad"),
  },
  {
    title: "Availability, 24h",
    note: "Share of the last day the target was up",
    query: 'avg(avg_over_time(up{job="rateboard-backend"}[24h]))',
    format: (value) => percent(value),
    tone: (value) => (value >= 0.99 ? "good" : "bad"),
  },
  {
    title: "Request rate",
    note: "Requests per second, last 5 minutes",
    query: "sum(rate(rateboard_http_requests_total[5m])) or vector(0)",
    format: (value) => `${value.toFixed(2)} /s`,
  },
  {
    title: "Error rate",
    note: "Share of requests that failed, last 5 minutes",
    query:
      '(sum(rate(rateboard_http_requests_total{status=~"5.."}[5m])) or vector(0)) / clamp_min(sum(rate(rateboard_http_requests_total[5m])) or vector(0), 1e-9)',
    format: (value) => percent(value),
    tone: (value) => (value < 0.01 ? "good" : "bad"),
  },
  {
    title: "Latency, p50",
    note: "Median response time, last 5 minutes",
    query:
      "histogram_quantile(0.50, sum(rate(rateboard_http_request_duration_seconds_bucket[5m])) by (le))",
    format: (value) => seconds(value),
  },
  {
    title: "Latency, p95",
    note: "95th percentile response time, last 5 minutes",
    query:
      "histogram_quantile(0.95, sum(rate(rateboard_http_request_duration_seconds_bucket[5m])) by (le))",
    format: (value) => seconds(value),
    tone: (value) => (value < 1 ? "good" : "bad"),
  },
];

const root = document.querySelector("#cards");
const updated = document.querySelector("#updated");

load();
setInterval(load, 30000);

async function load() {
  const values = await Promise.all(cards.map((card) => query(card.query)));
  root.replaceChildren(
    ...cards.map((card, index) => render(card, values[index])),
  );
  updated.textContent = `Updated ${new Date().toLocaleTimeString()}`;
}

async function query(expression) {
  const response = await fetch(
    `/healthz/api/v1/query?query=${encodeURIComponent(expression)}`,
  );
  if (!response.ok) return null;
  const body = await response.json();
  const sample = body.data && body.data.result && body.data.result[0];
  if (!sample) return null;
  const value = Number(sample.value[1]);
  return Number.isFinite(value) ? value : null;
}

function render(card, value) {
  const article = document.createElement("article");
  article.className = "card";
  const title = document.createElement("h2");
  title.textContent = card.title;
  const number = document.createElement("p");
  number.textContent = value === null ? "—" : card.format(value);
  if (value !== null && card.tone) number.className = card.tone(value);
  const note = document.createElement("p");
  note.className = "note";
  note.textContent = card.note;
  article.append(title, number, note);
  return article;
}

function percent(value) {
  return `${(value * 100).toFixed(2)}%`;
}

function seconds(value) {
  if (value < 1) return `${Math.round(value * 1000)} ms`;
  return `${value.toFixed(2)} s`;
}
