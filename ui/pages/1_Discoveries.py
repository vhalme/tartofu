import streamlit as st
from sqlalchemy import text

from app.db import engine

st.set_page_config(page_title="Tartofu — Discoveries", layout="wide")
st.title("Discoveries")
st.caption("Candidate tickers surfaced by screening. Most recent first.")

SCREEN_LABELS = {
    "13f_cluster_add": "13F cluster add",
    "insider_cluster_buy": "Insider cluster buy",
    "insider_big_bet": "Insider big bet",
    "sec_event_signal": "SEC event signal",
    "news_spike": "News spike",
    "cross_signal": "Cross-signal (confirmed)",
}

with engine.connect() as conn:
    rows = conn.execute(
        text(
            """
            SELECT id, ticker, cusip, screen, score, raw_score,
                   evidence, seen_at
            FROM discovery_candidates
            WHERE seen_at > NOW() - INTERVAL '90 days'
            ORDER BY seen_at DESC, score DESC
            LIMIT 200
            """
        )
    ).mappings().all()

if not rows:
    st.info("No candidates yet. Run `make screens` to populate.")
    st.stop()

st.sidebar.header("Filters")
screens_present = sorted({r["screen"] for r in rows})
screen_filter = st.sidebar.multiselect(
    "Screen", screens_present, default=screens_present
)

filtered = [r for r in rows if r["screen"] in screen_filter]

st.write(f"**{len(filtered)} candidates**")


def _fmt_usd(val) -> str:
    try:
        return f"${float(val):,.0f}"
    except (TypeError, ValueError):
        return str(val) if val is not None else "—"


def _render_13f(evidence: dict) -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric("Adders", int(evidence.get("n_adders", 0)) or "—")
    c2.metric("Total added", _fmt_usd(evidence.get("total_added_value_usd")))
    c3.metric("Period", evidence.get("period_of_report", "—"))

    adders = evidence.get("adders") or []
    if adders:
        st.write("**Filers adding:**")
        for a in adders:
            st.write(f"- {a.get('name', a.get('cik', '?'))} — {_fmt_usd(a.get('value_usd'))}")


def _render_insider(evidence: dict) -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric("Insider buyers", int(evidence.get("n_buyers", 0)) or "—")
    c2.metric("Total bought", _fmt_usd(evidence.get("total_bought_value_usd")))
    c3.metric(
        f"Window ({evidence.get('window_days', '?')}d)",
        evidence.get("latest_buy", "—"),
    )

    buyers = evidence.get("buyers") or []
    if buyers:
        st.write("**Insiders buying:**")
        for b in buyers:
            title = b.get("title") or ""
            title_s = f" ({title})" if title else ""
            st.write(
                f"- {b.get('name', b.get('cik', '?'))}{title_s} — "
                f"{_fmt_usd(b.get('value_usd'))} on {b.get('last_date', '?')}"
            )


def _render_big_bet(evidence: dict) -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric("Biggest bet", _fmt_usd(evidence.get("max_bet_value_usd")))
    c2.metric("Total (all big bets)", _fmt_usd(evidence.get("total_big_bet_value_usd")))
    c3.metric(
        f"Window ({evidence.get('window_days', '?')}d)",
        evidence.get("latest_bet", "—"),
    )

    bets = evidence.get("bets") or []
    if bets:
        st.write("**Insiders buying big:**")
        for b in bets:
            title = b.get("title") or ""
            title_s = f" ({title})" if title else ""
            st.write(
                f"- {b.get('name', b.get('cik', '?'))}{title_s} — "
                f"{_fmt_usd(b.get('value_usd'))} on {b.get('date', '?')}"
            )


def _render_sec_event(evidence: dict) -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric("Top signal", evidence.get("top_signal_item", "—"))
    c2.metric("8-Ks in window", int(evidence.get("n_events", 0)) or "—")
    c3.metric(f"Window ({evidence.get('window_days', '?')}d)", "recent")

    st.write(f"**{evidence.get('top_signal_label', '')}**")
    signal_items = evidence.get("signal_items") or []
    if signal_items:
        st.write("Items flagged: " + ", ".join(signal_items))

    events = evidence.get("events") or []
    if events:
        st.write("**Filings:**")
        for e in events:
            sigs = ", ".join(e.get("signal_items") or []) or "—"
            url = e.get("raw_url")
            link = f"[filing]({url})" if url else ""
            st.write(
                f"- {e.get('filing_date', '?')} · items {sigs} · "
                f"{e.get('accession', '?')} {link}"
            )


def _render_news_spike(evidence: dict) -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric(
        f"Recent ({evidence.get('window_days', '?')}d)",
        int(evidence.get("recent_news_count", 0)) or "—",
    )
    c2.metric(
        f"Baseline ({evidence.get('baseline_days', '?')}d)",
        int(evidence.get("baseline_news_count", 0)) or "—",
    )
    c3.metric("Spike ratio", f"{float(evidence.get('spike_ratio') or 0):.1f}×")

    headlines = evidence.get("headlines") or []
    if headlines:
        st.write("**Recent headlines:**")
        for h in headlines:
            src = h.get("source") or "?"
            date = (h.get("published_at") or "")[:10]
            url = h.get("url")
            headline = h.get("headline", "?")
            link = f"[{headline}]({url})" if url else headline
            st.write(f"- _{date}_ · {src} · {link}")


def _render_cross(evidence: dict) -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric("Screens agreeing", int(evidence.get("n_screens", 0)) or "—")
    c2.metric("Max source score", f"{float(evidence.get('max_source_score') or 0):.2f}")
    c3.metric(f"Window ({evidence.get('window_days', '?')}d)", "confirmed")

    screens = evidence.get("screens") or []
    if screens:
        labels = [SCREEN_LABELS.get(s, s) for s in screens]
        st.write("**Appears in:** " + ", ".join(labels))

    sources = evidence.get("sources") or []
    if sources:
        st.write("**Sources:**")
        for src in sources:
            sc = float(src.get("score", 0))
            st.write(
                f"- {SCREEN_LABELS.get(src.get('screen', ''), src.get('screen', '?'))}  "
                f"· score {sc:.2f}  · seen {src.get('seen_at', '?')[:10]}"
            )


RENDERERS = {
    "13f_cluster_add": _render_13f,
    "insider_cluster_buy": _render_insider,
    "insider_big_bet": _render_big_bet,
    "sec_event_signal": _render_sec_event,
    "news_spike": _render_news_spike,
    "cross_signal": _render_cross,
}

for row in filtered:
    evidence = row["evidence"] or {}
    label = evidence.get("issuer_name") or row["ticker"] or row["cusip"] or "?"
    screen_label = SCREEN_LABELS.get(row["screen"], row["screen"])

    header = (
        f"**{label}**  ·  {screen_label}  ·  "
        f"score {float(row['score']):.2f}  ·  "
        f"{row['seen_at'].strftime('%Y-%m-%d')}"
    )
    with st.expander(header, expanded=False):
        renderer = RENDERERS.get(row["screen"])
        if renderer:
            renderer(evidence)
        else:
            st.write(evidence)

        with st.expander("Raw evidence JSON", expanded=False):
            st.json(evidence)
