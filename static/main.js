const state = {
  data: null,
  filter: "ALL",
  selectedTicker: null,
};

const fmtPct = (value) => {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  const sign = value > 0 ? "+" : "";
  return `${sign}${Number(value).toFixed(2)}%`;
};

const fmtPrice = (value, currency = "USD") => {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    maximumFractionDigits: value > 100 ? 2 : 3,
  }).format(value);
};

const cssMove = (value) => {
  if (!value) return "";
  return value > 0 ? "up" : "down";
};

const scoreClass = (score) => {
  if (score >= 20) return "positive";
  if (score <= -20) return "negative";
  return "";
};

const thesisLabel = (direction) => (direction === "SHORT" ? "Short tézis" : "Long tézis");

async function loadDashboard() {
  const refreshBtn = document.querySelector("#refreshBtn");
  refreshBtn.disabled = true;
  refreshBtn.textContent = "…";
  try {
    const response = await fetch(`/api/dashboard?ts=${Date.now()}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.data = await response.json();
    if (!state.selectedTicker && state.data.candidates.length) {
      state.selectedTicker = state.data.candidates[0].ticker;
    }
    render();
  } catch (error) {
    document.querySelector("#watchRows").innerHTML = `
      <tr><td colspan="7">Nem sikerült betölteni az adatokat: ${error.message}</td></tr>
    `;
  } finally {
    refreshBtn.disabled = false;
    refreshBtn.textContent = "↻";
  }
}

function renderMetrics() {
  const summary = state.data.summary;
  document.querySelector("#metricNames").textContent = summary.names;
  document.querySelector("#metricLong").textContent = `${summary.long_exposure_pct.toFixed(1)}%`;
  document.querySelector("#metricShort").textContent = `${summary.short_exposure_pct.toFixed(1)}%`;
  document.querySelector("#metricSignal").textContent = summary.average_signal.toFixed(1);
  document.querySelector("#riskNote").textContent = state.data.risk_note;
  const generated = new Date(state.data.generated_at);
  document.querySelector("#freshness").textContent = `Utolsó adatcsomag: ${generated.toLocaleString()} · ${summary.seed_names} seed + ${summary.dynamic_names}/${summary.dynamic_screened} dinamikus jelölt átment · screener frissítés kb. ${summary.discovery_refresh_minutes} percenként`;
}

function filteredCandidates() {
  if (!state.data) return [];
  return state.data.candidates.filter((candidate) => {
    if (state.filter === "ALL") return true;
    return candidate.direction === state.filter;
  });
}

function renderRows() {
  const rows = filteredCandidates().map((candidate) => {
    const quote = candidate.quote || {};
    const signal = candidate.signal || {};
    const isSelected = candidate.ticker === state.selectedTicker;
    const directionClass = candidate.direction.toLowerCase();
    return `
      <tr data-ticker="${candidate.ticker}" class="${isSelected ? "selected" : ""}">
        <td>
          <span class="ticker">${candidate.ticker}</span>
          <span class="subtext">${candidate.company}</span>
          ${candidate.dynamic ? '<span class="subtext dynamic-note">Dinamikus jelölt</span>' : ''}
        </td>
        <td><span class="badge ${directionClass}">${thesisLabel(candidate.direction)}</span></td>
        <td>${fmtPrice(quote.regular_market_price, quote.currency || "USD")}</td>
        <td class="${cssMove(quote.day_change_pct)}">${fmtPct(quote.day_change_pct)}</td>
        <td class="${cssMove(quote.month_change_pct)}">${fmtPct(quote.month_change_pct)}</td>
        <td class="signal ${scoreClass(signal.score)}">${signal.score ?? "--"}</td>
        <td>${signal.action || candidate.status}</td>
      </tr>
    `;
  });
  document.querySelector("#watchRows").innerHTML = rows.join("");
  document.querySelectorAll("#watchRows tr").forEach((row) => {
    row.addEventListener("click", () => {
      state.selectedTicker = row.dataset.ticker;
      render();
    });
  });
}

function drawSparkline(canvas, history, direction) {
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  canvas.width = rect.width * dpr;
  canvas.height = rect.height * dpr;
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, rect.width, rect.height);
  const points = (history || []).slice(-90);
  if (points.length < 2) return;
  const values = points.map((point) => point.close);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const pad = 12;
  const width = rect.width - pad * 2;
  const height = rect.height - pad * 2;
  ctx.lineWidth = 2;
  ctx.strokeStyle = direction === "SHORT" ? "#b23030" : "#0a7b53";
  ctx.beginPath();
  points.forEach((point, index) => {
    const x = pad + (index / (points.length - 1)) * width;
    const range = max - min || 1;
    const y = pad + height - ((point.close - min) / range) * height;
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
}

function sourceLinks(candidate) {
  const sources = state.data.sources || {};
  return (candidate.source_refs || [])
    .map((ref) => sources[ref])
    .filter(Boolean)
    .map((source) => `<a href="${source.url}" target="_blank" rel="noreferrer">${source.label}</a>`)
    .join(" · ");
}

function renderDetail() {
  const panel = document.querySelector("#detailPanel");
  const candidate = state.data.candidates.find((row) => row.ticker === state.selectedTicker);
  if (!candidate) {
    panel.innerHTML = `<div class="empty-state">Válassz egy tickert a részletekhez.</div>`;
    return;
  }
  const quote = candidate.quote || {};
  const signal = candidate.signal || {};
  const news = (candidate.news && candidate.news.items ? candidate.news.items : []).slice(0, 5);
  panel.innerHTML = `
    <div class="detail-head">
      <div>
        <h2>${candidate.ticker} · ${candidate.company}</h2>
        <p class="subtext">${candidate.bucket} · ${thesisLabel(candidate.direction)} · aktuális jelzés: ${signal.action || "nincs jelzés"}</p>
        <p class="subtext">${fmtPrice(quote.regular_market_price, quote.currency || "USD")} · ${fmtPct(quote.day_change_pct)} ma</p>
      </div>
      <div class="score-ring ${scoreClass(signal.score)}">${signal.score ?? "--"}</div>
    </div>
    <canvas class="sparkline" id="sparkline"></canvas>
    <div class="detail-section">
      <h3>Befektetési tézis</h3>
      <p>${candidate.thesis}</p>
    </div>
    ${candidate.dynamic ? `
      <div class="detail-section">
        <h3>Miért került be automatikusan?</h3>
        <p>${candidate.discovery_reason || "Aktuális piaci szűrőből érkezett dinamikus jelölt."}</p>
      </div>
    ` : ""}
    <div class="detail-section">
      <h3>Árfolyamkép</h3>
      <p>Az 1 hó hozam visszatekintő számítás: aktuális árfolyam / ${quote.month_change_base_date || "kb. 22 kereskedési nappal korábbi"} záróár mínusz 1. Ez nem egyhavi előrejelzés. A tézis iránya ettől külön mező; ha a momentum gyenge, az akció mező ezért maradhat várakozás.</p>
    </div>
    <div class="detail-section">
      <h3>Miért most</h3>
      <p>${candidate.why_now}</p>
    </div>
    <div class="detail-section">
      <h3>Trigger szabályok</h3>
      <ul class="rule-list">
        <li><strong>Belépés:</strong> ${candidate.entry_rule}</li>
        <li><strong>Kilépés:</strong> ${candidate.exit_rule}</li>
        <li><strong>Kill switch:</strong> ${candidate.kill_switch}</li>
      </ul>
    </div>
    <div class="detail-section">
      <h3>Első elutasítási ok</h3>
      <p>${candidate.first_rejection}</p>
    </div>
    <div class="detail-section">
      <h3>Friss hírek</h3>
      <ul class="news-list">
        ${news.map((item) => `
          <li>
            <a href="${item.link}" target="_blank" rel="noreferrer">${item.title}</a>
            <span class="subtext">${item.source || "Hírforrás"} · hírpontszám ${item.sentiment_score}</span>
          </li>
        `).join("") || "<li>Nincs friss hír.</li>"}
      </ul>
    </div>
    <div class="detail-section">
      <h3>Források</h3>
      <p>${sourceLinks(candidate) || "Nincs kézi forrás megadva."}</p>
    </div>
  `;
  drawSparkline(document.querySelector("#sparkline"), quote.history || [], candidate.direction);
}

function render() {
  if (!state.data) return;
  renderMetrics();
  renderRows();
  renderDetail();
}

document.querySelector("#refreshBtn").addEventListener("click", loadDashboard);
document.querySelectorAll(".filter").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".filter").forEach((btn) => btn.classList.remove("active"));
    button.classList.add("active");
    state.filter = button.dataset.filter;
    const first = filteredCandidates()[0];
    if (first && !filteredCandidates().some((row) => row.ticker === state.selectedTicker)) {
      state.selectedTicker = first.ticker;
    }
    render();
  });
});

loadDashboard();
setInterval(loadDashboard, 5 * 60 * 1000);
