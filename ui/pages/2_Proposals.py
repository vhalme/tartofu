from datetime import datetime, timezone

import streamlit as st
from sqlalchemy import text

from app.db import engine

st.set_page_config(page_title="Tartofu — Proposals", layout="wide")
st.title("Proposals")
st.caption("LLM-generated trade proposals. Reviewed through the 4-gate threshold.")

GATE_ORDER = ["conviction", "edge", "confirmation", "portfolio"]

with engine.connect() as conn:
    rows = conn.execute(
        text(
            """
            SELECT id, ticker, action, conviction, expected_move_pct,
                   time_horizon_days, thesis, llm_proposal, gate_results,
                   context, all_gates_passed, approved_at, rejected_at,
                   generated_at
            FROM trade_proposals
            ORDER BY generated_at DESC
            LIMIT 200
            """
        )
    ).mappings().all()

if not rows:
    st.info("No proposals yet. Run `make decisions` to generate some.")
    st.stop()

st.sidebar.header("Filters")
actions_present = sorted({r["action"] for r in rows})
action_filter = st.sidebar.multiselect(
    "Action", actions_present, default=actions_present
)
only_passed = st.sidebar.checkbox("Only all-gates-passed", value=False)
min_conviction = st.sidebar.slider("Min conviction", 0, 10, 0)

filtered = [
    r
    for r in rows
    if r["action"] in action_filter
    and r["conviction"] >= min_conviction
    and (not only_passed or r["all_gates_passed"])
]

st.write(f"**{len(filtered)} proposals**")


def _status_emoji(passed: bool) -> str:
    return "✅" if passed else "❌"


def _action_color(action: str) -> str:
    return {"buy": "🟢", "sell": "🔴", "hold": "⚪"}.get(action, "•")


def _gate_summary(gate_results: list) -> str:
    """Render gates in fixed order, showing which failed."""
    by_gate = {g["gate"]: g for g in gate_results}
    parts = []
    for gate in GATE_ORDER:
        g = by_gate.get(gate)
        if g is None:
            continue
        parts.append(f"{_status_emoji(g['passed'])} {gate}")
    return "  ·  ".join(parts)


for row in filtered:
    action = row["action"]
    header_status = "PASSED" if row["all_gates_passed"] else "blocked"
    header = (
        f"{_action_color(action)} **{row['ticker']}**  ·  "
        f"{action.upper()}  ·  conv {row['conviction']}/10  ·  "
        f"{float(row['expected_move_pct']):+.1f}% in {row['time_horizon_days']}d  ·  "
        f"{header_status}  ·  "
        f"{row['generated_at'].strftime('%Y-%m-%d %H:%M')}"
    )

    with st.expander(header, expanded=False):
        st.write(f"**Thesis:** {row['thesis']}")

        st.write("**Gates**")
        for gate_name in GATE_ORDER:
            g = next(
                (x for x in row["gate_results"] if x["gate"] == gate_name), None
            )
            if g:
                st.write(f"- {_status_emoji(g['passed'])} **{gate_name}** — {g['reason']}")

        lp = row["llm_proposal"] or {}
        ev = lp.get("key_evidence") or []
        if ev:
            st.write("**Key evidence**")
            for e in ev:
                src = e.get("source", "?")
                fact = e.get("fact", "")
                date = e.get("date") or ""
                date_s = f" _{date}_" if date else ""
                st.write(f"- **[{src}]** {fact}{date_s}")

        risks = lp.get("risks") or []
        if risks:
            st.write("**Risks**")
            for r in risks:
                st.write(f"- {r}")

        ctx = row["context"] or {}
        price = ctx.get("price") or {}
        if price:
            def _pct(v) -> str:
                return f"{v:+.1f}%" if v is not None else "—"

            p1, p2, p3, p4 = st.columns(4)
            p1.metric("Close", f"${price.get('latest_close', '?')}")
            p2.metric("30d", _pct(price.get("pct_30d")))
            p3.metric("vs MA50", _pct(price.get("pct_above_ma50")))
            p4.metric("vs MA200", _pct(price.get("pct_above_ma200")))

        screens = ctx.get("screens") or []
        if screens:
            screen_names = sorted({s["screen"] for s in screens})
            st.write(f"**Screens agreeing:** {', '.join(screen_names)}")

        col_a, col_b, col_c = st.columns([1, 1, 4])
        already_decided = bool(row["approved_at"] or row["rejected_at"])
        if row["approved_at"]:
            col_c.success(f"Approved {row['approved_at'].strftime('%Y-%m-%d %H:%M')}")
        elif row["rejected_at"]:
            col_c.info(f"Rejected {row['rejected_at'].strftime('%Y-%m-%d %H:%M')}")
        elif not row["all_gates_passed"]:
            col_c.caption("Blocked by gates — no human decision needed.")
        else:
            if col_a.button("Approve", key=f"approve-{row['id']}"):
                with engine.begin() as conn:
                    conn.execute(
                        text(
                            "UPDATE trade_proposals SET approved_at = :now, rejected_at = NULL WHERE id = :id"
                        ),
                        {"now": datetime.now(timezone.utc), "id": row["id"]},
                    )
                st.rerun()
            if col_b.button("Reject", key=f"reject-{row['id']}"):
                with engine.begin() as conn:
                    conn.execute(
                        text(
                            "UPDATE trade_proposals SET rejected_at = :now, approved_at = NULL WHERE id = :id"
                        ),
                        {"now": datetime.now(timezone.utc), "id": row["id"]},
                    )
                st.rerun()

        with st.expander("Raw LLM proposal JSON", expanded=False):
            st.json(lp)
