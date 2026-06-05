from __future__ import annotations

import json
import math
import os
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "watchlist.json"
STATIC_DIR = ROOT / "static"
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("TRADE_MONITOR_PORT", "8765"))
PORT = int(os.environ.get("PORT", str(PORT)))
REQUEST_HEADERS = {"User-Agent": "Mozilla/5.0 TradeMonitor/1.0"}
CACHE_TTL_SECONDS = 240
NEWS_CACHE_TTL_SECONDS = 900
DISCOVERY_CACHE_TTL_SECONDS = 900
MAX_DISCOVERED_CANDIDATES = 10
MAX_DISCOVERED_PER_SIDE = 5
SCREENER_SOURCES = {
    "day_gainers": "napi nyertesek",
    "day_losers": "napi vesztesek",
    "most_actives": "legaktívabb papírok",
}

_cache: dict[str, tuple[float, Any]] = {}

POSITIVE_WORDS = {
    "beat",
    "beats",
    "raise",
    "raises",
    "raised",
    "upgrade",
    "upgraded",
    "surge",
    "surges",
    "record",
    "strong",
    "growth",
    "accelerates",
    "accelerating",
    "backlog",
    "demand",
    "profit",
    "buyback",
    "guidance",
    "partnership",
    "contract",
    "deal",
    "outperform",
}

NEGATIVE_WORDS = {
    "miss",
    "misses",
    "cut",
    "cuts",
    "downgrade",
    "downgraded",
    "falls",
    "fell",
    "drop",
    "drops",
    "tumble",
    "tumbles",
    "weak",
    "weakness",
    "loss",
    "losses",
    "debt",
    "probe",
    "investigation",
    "lawsuit",
    "recall",
    "slow",
    "slower",
    "tariff",
    "margin",
    "cash burn",
    "warning",
    "pressure",
}


def _json_response(handler: SimpleHTTPRequestHandler, payload: Any, status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _read_watchlist() -> dict[str, Any]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def _cached(key: str, loader, ttl: int = CACHE_TTL_SECONDS):
    now = time.time()
    if key in _cache:
        created_at, value = _cache[key]
        if now - created_at < ttl:
            return value
    value = loader()
    _cache[key] = (now, value)
    return value


def _fetch_json(url: str, timeout: int = 15) -> Any:
    req = urllib.request.Request(url, headers=REQUEST_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _fetch_text(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers=REQUEST_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _safe_symbol(symbol: str) -> bool:
    if not symbol or len(symbol) > 8:
        return False
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ.-")
    return all(char in allowed for char in symbol.upper())


def _candidate_from_screener_quote(quote: dict[str, Any], screener_id: str) -> dict[str, Any] | None:
    symbol = str(quote.get("symbol") or "").upper().strip()
    if not _safe_symbol(symbol):
        return None
    if quote.get("quoteType") not in (None, "EQUITY"):
        return None

    price = _clean_float(quote.get("regularMarketPrice"))
    change_pct = _clean_float(quote.get("regularMarketChangePercent"))
    volume = int(quote.get("regularMarketVolume") or quote.get("averageDailyVolume3Month") or 0)
    if price is None or price < 2 or change_pct is None:
        return None
    if volume and volume < 300_000:
        return None

    if screener_id == "day_losers" or change_pct <= -6:
        direction = "SHORT"
        weight = -2.5
        action_word = "negatív árfolyam- és hírfolyam-megerősítés"
    elif screener_id == "day_gainers" or change_pct >= 5:
        direction = "LONG"
        weight = 2.5
        action_word = "pozitív árfolyam- és hírfolyam-megerősítés"
    else:
        return None

    company = quote.get("shortName") or quote.get("longName") or symbol
    screener_label = SCREENER_SOURCES.get(screener_id, screener_id)
    move = round(change_pct, 2)
    abs_move = abs(move)
    return {
        "ticker": symbol,
        "company": company,
        "direction": direction,
        "bucket": "D - dinamikus piaci jelölt",
        "starter_weight_pct": weight,
        "dynamic": True,
        "discovery_score": min(100, round(abs_move * 4 + min(volume / 1_000_000, 20))),
        "discovery_reason": f"Frissen megjelent a Yahoo Finance {screener_label} szűrőjében: {move:+.2f}% napi elmozdulás.",
        "thesis": (
            f"Dinamikus jelölt: a papír aktuális top mover/aktivitási szűrőből került be. "
            f"Ez nem kész befektetési tézis, hanem friss piaci anomália, amely további hírellenőrzést és likviditási vizsgálatot igényel."
        ),
        "why_now": f"A {screener_label} listán aktuálisan kiugró mozgást mutat ({move:+.2f}%).",
        "entry_rule": f"Csak akkor vizsgálandó, ha az árfolyammozgást {action_word}, megfelelő volumen és friss hír is alátámasztja.",
        "exit_rule": "Kilépés/levétel a figyelőről, ha a momentum visszafordul, a hírfolyam ellentmond a setupnak, vagy a likviditás/borrow nem megfelelő.",
        "first_rejection": "A dinamikus top moverek gyakran egyszeri hírre vagy technikai túllövésre mozognak; tartós edge csak forrásellenőrzés után állítható.",
        "kill_switch": "20 napos mozgóátlag visszatesztjének elbukása vagy ellentétes friss hírpontszám.",
        "catalysts": ["top mover lista", "friss hírfolyam", "volumen / likviditás"],
        "source_refs": [],
    }


def discover_candidates() -> list[dict[str, Any]]:
    def load() -> list[dict[str, Any]]:
        candidates_by_ticker: dict[str, dict[str, Any]] = {}
        for screener_id in SCREENER_SOURCES:
            url = (
                "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?"
                f"scrIds={urllib.parse.quote(screener_id)}&count=25"
            )
            try:
                data = _fetch_json(url)
            except Exception:
                continue
            result = (data.get("finance", {}).get("result") or [None])[0]
            for quote in (result or {}).get("quotes", []):
                candidate = _candidate_from_screener_quote(quote, screener_id)
                if not candidate:
                    continue
                existing = candidates_by_ticker.get(candidate["ticker"])
                if not existing or candidate["discovery_score"] > existing.get("discovery_score", 0):
                    candidates_by_ticker[candidate["ticker"]] = candidate
        longs = [candidate for candidate in candidates_by_ticker.values() if candidate.get("direction") == "LONG"]
        shorts = [candidate for candidate in candidates_by_ticker.values() if candidate.get("direction") == "SHORT"]
        longs.sort(key=lambda item: item.get("discovery_score", 0), reverse=True)
        shorts.sort(key=lambda item: item.get("discovery_score", 0), reverse=True)
        balanced = longs[:MAX_DISCOVERED_PER_SIDE] + shorts[:MAX_DISCOVERED_PER_SIDE]
        return sorted(balanced, key=lambda item: item.get("discovery_score", 0), reverse=True)[:MAX_DISCOVERED_CANDIDATES]

    return _cached("discover:candidates", load, ttl=DISCOVERY_CACHE_TTL_SECONDS)


def _pct_change(new: float | None, old: float | None) -> float | None:
    if new is None or old in (None, 0):
        return None
    return (new / old - 1) * 100


def _clean_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return round(num, 4)


def get_quote(ticker: str) -> dict[str, Any]:
    ticker = ticker.upper().strip()

    def load() -> dict[str, Any]:
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            f"{urllib.parse.quote(ticker)}?range=6mo&interval=1d&includePrePost=false"
        )
        data = _fetch_json(url)
        result = (data.get("chart", {}).get("result") or [None])[0]
        if not result:
            raise ValueError(f"No chart data for {ticker}")
        meta = result.get("meta", {})
        timestamps = result.get("timestamp") or []
        quote = (result.get("indicators", {}).get("quote") or [{}])[0]
        closes = quote.get("close") or []
        volumes = quote.get("volume") or []
        rows = []
        for ts, close, volume in zip(timestamps, closes, volumes):
            close_value = _clean_float(close)
            if close_value is None:
                continue
            rows.append(
                {
                    "date": datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat(),
                    "close": close_value,
                    "volume": int(volume or 0),
                }
            )

        latest = _clean_float(meta.get("regularMarketPrice"))
        previous_close = _clean_float(meta.get("previousClose"))
        if rows:
            latest = latest if latest is not None else rows[-1]["close"]
            if len(rows) > 1:
                previous_close = rows[-2]["close"]

        closes_clean = [row["close"] for row in rows]
        ma20 = sum(closes_clean[-20:]) / min(20, len(closes_clean)) if closes_clean else None
        ma50 = sum(closes_clean[-50:]) / min(50, len(closes_clean)) if closes_clean else None
        high_6m = max(closes_clean) if closes_clean else None
        low_6m = min(closes_clean) if closes_clean else None

        month_base = rows[-22] if len(closes_clean) > 22 else None
        three_month_base = rows[-65] if len(closes_clean) > 65 else None

        return {
            "ticker": ticker,
            "currency": meta.get("currency", "USD"),
            "exchange": meta.get("exchangeName"),
            "regular_market_price": latest,
            "previous_close": previous_close,
            "day_change_pct": _pct_change(latest, previous_close),
            "month_change_pct": _pct_change(latest, month_base["close"]) if month_base else None,
            "month_change_base_date": month_base["date"] if month_base else None,
            "month_change_base_close": month_base["close"] if month_base else None,
            "three_month_change_pct": _pct_change(latest, three_month_base["close"]) if three_month_base else None,
            "three_month_change_base_date": three_month_base["date"] if three_month_base else None,
            "three_month_change_base_close": three_month_base["close"] if three_month_base else None,
            "ma20": round(ma20, 4) if ma20 else None,
            "ma50": round(ma50, 4) if ma50 else None,
            "distance_to_ma20_pct": _pct_change(latest, ma20),
            "distance_to_ma50_pct": _pct_change(latest, ma50),
            "high_6m": high_6m,
            "low_6m": low_6m,
            "history": rows,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }

    return _cached(f"quote:{ticker}", load)


def _news_score(text: str) -> int:
    lower = text.lower()
    score = 0
    for word in POSITIVE_WORDS:
        if word in lower:
            score += 1
    for word in NEGATIVE_WORDS:
        if word in lower:
            score -= 1
    return max(-3, min(3, score))


def get_news(ticker: str, company: str = "") -> dict[str, Any]:
    ticker = ticker.upper().strip()

    def load() -> dict[str, Any]:
        terms = f"{ticker} {company} stock earnings guidance analyst OR shares when:10d".strip()
        query = urllib.parse.quote(terms)
        url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
        xml_text = _fetch_text(url)
        root = ET.fromstring(xml_text)
        items = []
        for item in root.findall("./channel/item")[:12]:
            title = item.findtext("title") or ""
            link = item.findtext("link") or ""
            pub_date_raw = item.findtext("pubDate") or ""
            source_node = item.find("source")
            source = source_node.text if source_node is not None else ""
            published = pub_date_raw
            try:
                published = parsedate_to_datetime(pub_date_raw).astimezone(timezone.utc).isoformat()
            except Exception:
                pass
            items.append(
                {
                    "title": title,
                    "link": link,
                    "source": source,
                    "published": published,
                    "sentiment_score": _news_score(title),
                }
            )
        avg_score = sum(item["sentiment_score"] for item in items) / len(items) if items else 0
        return {
            "ticker": ticker,
            "items": items,
            "news_score": round(avg_score, 2),
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }

    return _cached(f"news:{ticker}", load, ttl=NEWS_CACHE_TTL_SECONDS)


def build_signal(candidate: dict[str, Any], quote: dict[str, Any], news: dict[str, Any]) -> dict[str, Any]:
    direction = candidate.get("direction", "LONG").upper()
    price = quote.get("regular_market_price")
    technical = 0.0
    if quote.get("distance_to_ma20_pct") is not None:
        technical += max(-25, min(25, quote["distance_to_ma20_pct"] * 1.4))
    if quote.get("distance_to_ma50_pct") is not None:
        technical += max(-25, min(25, quote["distance_to_ma50_pct"] * 1.0))
    if quote.get("month_change_pct") is not None:
        technical += max(-20, min(20, quote["month_change_pct"] * 0.75))

    news_component = max(-30, min(30, (news.get("news_score") or 0) * 10))
    thesis_bias = 8 if candidate.get("bucket", "").startswith("A") else 2
    raw = technical + news_component + thesis_bias
    if direction == "SHORT":
        raw = -raw
    score = int(max(-100, min(100, round(raw))))

    action = "VÁRAKOZÁS"
    if score >= 45:
        action = "LONG JEL / VÉTELI FIGYELŐ" if direction == "LONG" else "SHORT JEL / SHORT FIGYELŐ"
    elif score >= 20:
        action = "ENYHE LONG" if direction == "LONG" else "ENYHE SHORT"
    elif score <= -45:
        action = "KILÉPÉS / COVER FIGYELŐ" if direction == "SHORT" else "KERÜLÉS / TRIM FIGYELŐ"
    elif score <= -20:
        action = "ÓVATOSSÁG / COVER FIGYELŐ" if direction == "SHORT" else "ÓVATOSSÁG"

    risk = "közepes"
    if abs(score) < 20:
        risk = "bizonytalan"
    if abs(score) > 60:
        risk = "erős jel, de emberi ellenőrzés továbbra is kell"

    return {
        "ticker": candidate["ticker"],
        "direction": direction,
        "price": price,
        "score": score,
        "action": action,
        "risk": risk,
        "explain": {
            "technical_component": round(technical, 1),
            "news_component": round(news_component, 1),
            "thesis_bias": thesis_bias,
            "inverted_for_short": direction == "SHORT",
        },
        "rules": {
            "entry": candidate.get("entry_rule"),
            "exit": candidate.get("exit_rule"),
            "kill_switch": candidate.get("kill_switch"),
        },
    }


def enrich_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    result = dict(candidate)
    try:
        quote = get_quote(candidate["ticker"])
        news = get_news(candidate["ticker"], candidate.get("company", ""))
        signal = build_signal(candidate, quote, news)
        result.update({"quote": quote, "news": news, "signal": signal, "status": "ok"})
    except Exception as exc:
        result.update({"status": "error", "error": str(exc)})
    return result


def build_dashboard() -> dict[str, Any]:
    watchlist = _read_watchlist()
    seed_candidates = [dict(candidate, dynamic=False) for candidate in watchlist["candidates"]]
    seed_tickers = {candidate["ticker"].upper() for candidate in seed_candidates}
    discovered_candidates_raw = [
        candidate for candidate in discover_candidates() if candidate["ticker"].upper() not in seed_tickers
    ]
    candidates = seed_candidates + discovered_candidates_raw
    enriched = []
    with ThreadPoolExecutor(max_workers=min(8, len(candidates))) as executor:
        futures = {executor.submit(enrich_candidate, candidate): candidate for candidate in candidates}
        for future in as_completed(futures):
            enriched.append(future.result())
    order = {candidate["ticker"]: i for i, candidate in enumerate(seed_candidates)}

    def sort_key(row: dict[str, Any]) -> tuple[int, int, int]:
        if not row.get("dynamic"):
            return (0, order.get(row["ticker"], 999), 0)
        signal_score = abs(row.get("signal", {}).get("score", 0))
        discovery_score = row.get("discovery_score", 0)
        return (1, -max(signal_score, discovery_score), row.get("ticker", ""))

    seed_enriched = [row for row in enriched if not row.get("dynamic")]
    dynamic_enriched = [
        row
        for row in enriched
        if row.get("dynamic") and row.get("status") == "ok" and row.get("signal", {}).get("score", 0) >= 20
    ]
    enriched = seed_enriched + dynamic_enriched
    enriched.sort(key=sort_key)

    displayed_candidates = enriched
    long_exposure = sum(max(0, row.get("starter_weight_pct", 0)) for row in displayed_candidates)
    short_exposure = abs(sum(min(0, row.get("starter_weight_pct", 0)) for row in displayed_candidates))
    net_exposure = long_exposure - short_exposure
    avg_signal = (
        sum(row.get("signal", {}).get("score", 0) for row in enriched if row.get("status") == "ok")
        / max(1, len([row for row in enriched if row.get("status") == "ok"]))
    )
    return {
        "as_of": watchlist["as_of"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "risk_note": watchlist["risk_note"],
        "summary": {
            "names": len(displayed_candidates),
            "seed_names": len(seed_candidates),
            "dynamic_names": len(dynamic_enriched),
            "dynamic_screened": len(discovered_candidates_raw),
            "long_exposure_pct": round(long_exposure, 2),
            "short_exposure_pct": round(short_exposure, 2),
            "net_exposure_pct": round(net_exposure, 2),
            "average_signal": round(avg_signal, 1),
            "discovery_refresh_minutes": round(DISCOVERY_CACHE_TTL_SECONDS / 60),
        },
        "sources": watchlist.get("sources", {}),
        "candidates": enriched,
    }


class TradeMonitorHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        parsed = urllib.parse.urlparse(path)
        clean_path = parsed.path
        if clean_path == "/":
            return str(STATIC_DIR / "index.html")
        if clean_path.startswith("/static/"):
            return str(ROOT / clean_path.lstrip("/"))
        return str(STATIC_DIR / clean_path.lstrip("/"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/api/portfolio":
                _json_response(self, _read_watchlist())
            elif path == "/api/health":
                _json_response(self, {"status": "ok", "generated_at": datetime.now(timezone.utc).isoformat()})
            elif path == "/api/dashboard":
                _json_response(self, build_dashboard())
            elif path == "/api/quote":
                ticker = (params.get("ticker") or [""])[0]
                _json_response(self, get_quote(ticker))
            elif path == "/api/news":
                ticker = (params.get("ticker") or [""])[0]
                company = (params.get("company") or [""])[0]
                _json_response(self, get_news(ticker, company))
            else:
                super().do_GET()
        except Exception as exc:
            _json_response(self, {"error": str(exc)}, status=500)

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {format % args}")


def main() -> None:
    if not DATA_FILE.exists():
        raise SystemExit(f"Missing {DATA_FILE}")
    server = ThreadingHTTPServer((HOST, PORT), TradeMonitorHandler)
    display_host = "127.0.0.1" if HOST == "0.0.0.0" else HOST
    print(f"Trade monitor running: http://{display_host}:{PORT}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping trade monitor.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
