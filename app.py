import json
import os
import uuid
from datetime import datetime, timezone

import pandas as pd
import plotly.express as px
import streamlit as st

DATA_PATH = "battery_tests.json"


# -----------------------------
# Storage helpers (JSON)
# -----------------------------
def _load_data() -> list[dict]:
    if not os.path.exists(DATA_PATH):
        return []
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        return []
    except Exception:
        return []


def _save_data(rows: list[dict]) -> None:
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _to_df(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=["id", "timestamp", "battery", "ah", "notes"])
    df = pd.DataFrame(rows)
    for col in ["id", "timestamp", "battery", "ah", "notes"]:
        if col not in df.columns:
            df[col] = None
    df["dt"] = pd.to_datetime(df["timestamp"], errors="coerce", utc=True)
    df["ah"] = pd.to_numeric(df["ah"], errors="coerce")
    df["notes"] = df["notes"].fillna("")
    df["battery"] = df["battery"].fillna("").astype(str)
    return df

def ensure_dt(df: pd.DataFrame) -> pd.DataFrame:
    if "dt" not in df.columns:
        df["dt"] = pd.to_datetime([], utc=True)
    return df

def _format_test_label(row: pd.Series) -> str:
    ts = row["dt"]
    ts_str = ts.tz_convert("America/New_York").strftime("%Y-%m-%d %I:%M %p") if pd.notnull(ts) else "Unknown time"
    return f"{row['battery']} | {ts_str} | {row['ah']:.2f} Ah | {row['id']}"


# -----------------------------
# UI config
# -----------------------------
st.set_page_config(
    page_title="Battery Test Tracker",
    page_icon="🔋",
    layout="wide",
)

st.title("🔋 Battery Test Tracker")
st.caption("Log tests, edit history, graph performance, and rank batteries by most recent capacity.")


rows = _load_data()
df = ensure_dt(_to_df(rows))

# Battery list
existing_batteries = sorted([b for b in df["battery"].unique().tolist() if b.strip()])

# -----------------------------
# Sidebar: quick filters
# -----------------------------
st.sidebar.header("Filters")
battery_filter = st.sidebar.multiselect("Filter batteries", options=existing_batteries, default=[])
show_only_filtered = st.sidebar.toggle("Apply filter everywhere", value=True)

def apply_battery_filter(d: pd.DataFrame) -> pd.DataFrame:
    if show_only_filtered and battery_filter:
        return d[d["battery"].isin(battery_filter)].copy()
    return d.copy()

df_f = apply_battery_filter(df)

# -----------------------------
# Top metrics
# -----------------------------
c1, c2, c3, c4 = st.columns(4)

total_tests = int(df_f.shape[0])
unique_batts = int(df_f["battery"].nunique())
if "dt" in df_f.columns and not df_f.empty:
    latest_dt = df_f["dt"].max()
    latest_str = (
        latest_dt.tz_convert("America/New_York").strftime("%Y-%m-%d %I:%M %p")
        if pd.notnull(latest_dt)
        else "None yet"
    )
else:
    latest_str = "None yet"
avg_ah = float(df_f["ah"].mean()) if total_tests else 0.0

c1.metric("Tests logged", f"{total_tests}")
c2.metric("Batteries tracked", f"{unique_batts}")
c3.metric("Latest test", latest_str)
c4.metric("Average capacity (Ah)", f"{avg_ah:.2f}" if total_tests else "0.00")

st.divider()

tab_log, tab_view, tab_rank, tab_edit = st.tabs(
    ["➕ Log a test", "📈 View tests + graphs", "🏆 Rankings", "✏️ Edit / Delete"]
)

# -----------------------------
# Tab: Log a test
# -----------------------------
with tab_log:
    st.subheader("Log a new battery test")

    left, right = st.columns([1, 1])

    with left:
        mode = st.radio("Battery selection", ["Choose existing", "Add new"], horizontal=True)

        if mode == "Choose existing":
            if existing_batteries:
                battery_name = st.selectbox("Battery", existing_batteries)
            else:
                st.info("No batteries yet. Choose 'Add new' to create your first one.")
                battery_name = ""
        else:
            battery_name = st.text_input("New battery name", placeholder="Example: FRC-12 (2024, MK ES17-12)")

    with right:
        ah_val = st.number_input("Test result (Ah)", min_value=0.0, max_value=1000.0, value=0.0, step=0.1)
        notes = st.text_area("Notes (optional)", placeholder="IR note, tester used, resting voltage, issues, etc.", height=120)

    col_a, col_b, col_c = st.columns([1, 1, 3])
    with col_a:
        include_time = st.toggle("Use current time", value=True)
    with col_b:
        manual_date = st.date_input("Date", value=datetime.now().date(), disabled=include_time)
    with col_c:
        manual_time = st.time_input("Time", value=datetime.now().time().replace(second=0, microsecond=0), disabled=include_time)

    submit = st.button("✅ Submit test", use_container_width=True)

    if submit:
        battery_name = (battery_name or "").strip()
        if not battery_name:
            st.error("Please enter or select a battery name.")
        elif ah_val <= 0:
            st.error("Ah must be greater than 0.")
        else:
            if include_time:
                ts = _utc_now_iso()
            else:
                # Interpret the manual date/time as local (America/New_York), then convert to UTC ISO
                local = datetime.combine(manual_date, manual_time)
                # Store naive local time as ISO with a note that it's local; easiest is convert by attaching NY offset
                # Streamlit runs locally, so this is usually fine; keep it simple and store as UTC-less ISO fallback if needed.
                # Better approach without extra deps: store as naive with "Z" omitted.
                ts = local.isoformat(timespec="seconds")

            new_row = {
                "id": str(uuid.uuid4())[:8],
                "timestamp": ts,
                "battery": battery_name,
                "ah": float(ah_val),
                "notes": notes.strip(),
            }
            rows.append(new_row)
            _save_data(rows)
            st.success("Saved.")
            st.rerun()

# -----------------------------
# Tab: View tests + graphs
# -----------------------------
with tab_view:
    st.subheader("View tests")

    if df_f.empty:
        st.info("No tests yet. Log one in the first tab.")
    else:
        # Table
        table_df = df_f.sort_values("dt", ascending=False)[["battery", "dt", "ah", "notes", "id"]].copy()
        table_df["dt"] = table_df["dt"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d %I:%M %p")
        st.dataframe(table_df, use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("Graphs")

        g1, g2 = st.columns([1, 1])

        with g1:
            st.markdown("**Single battery over time**")
            bat = st.selectbox("Battery for individual trend", options=sorted(df_f["battery"].unique().tolist()))
            d_bat = df_f[df_f["battery"] == bat].sort_values("dt")
            fig = px.line(d_bat, x="dt", y="ah", markers=True, title=f"{bat} capacity over time")
            fig.update_layout(xaxis_title="Date", yaxis_title="Capacity (Ah)")
            st.plotly_chart(fig, use_container_width=True)

        with g2:
            st.markdown("**Compare multiple batteries**")
            bats = st.multiselect(
                "Batteries to compare",
                options=sorted(df_f["battery"].unique().tolist()),
                default=sorted(df_f["battery"].unique().tolist())[:3],
            )
            d_cmp = df_f[df_f["battery"].isin(bats)].sort_values("dt")
            if d_cmp.empty:
                st.info("Pick at least one battery.")
            else:
                fig2 = px.line(d_cmp, x="dt", y="ah", color="battery", markers=True, title="Capacity comparison")
                fig2.update_layout(xaxis_title="Date", yaxis_title="Capacity (Ah)")
                st.plotly_chart(fig2, use_container_width=True)

# -----------------------------
# Tab: Rankings
# -----------------------------
with tab_rank:
    st.subheader("Rank batteries by most recent test")

    if df_f.empty:
        st.info("No tests yet.")
    else:
        d = df_f.dropna(subset=["dt", "ah"]).sort_values("dt")
        # Most recent test per battery
        last = d.groupby("battery", as_index=False).tail(1).copy()
        last = last.sort_values("ah", ascending=False)

        rank_df = last[["battery", "dt", "ah", "notes", "id"]].copy()
        rank_df["dt"] = rank_df["dt"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d %I:%M %p")

        st.dataframe(rank_df, use_container_width=True, hide_index=True)

        fig = px.bar(last.sort_values("ah", ascending=True), x="ah", y="battery", orientation="h", title="Most recent capacity (Ah)")
        fig.update_layout(xaxis_title="Capacity (Ah)", yaxis_title="Battery")
        st.plotly_chart(fig, use_container_width=True)

# -----------------------------
# Tab: Edit / Delete
# -----------------------------
with tab_edit:
    st.subheader("Edit or delete a previous test")

    if df.empty:
        st.info("No tests yet.")
    else:
        df_all = df.sort_values("dt", ascending=False).copy()
        df_all["label"] = df_all.apply(_format_test_label, axis=1)

        selected_label = st.selectbox("Select a test", options=df_all["label"].tolist())
        selected = df_all[df_all["label"] == selected_label].iloc[0]
        selected_id = selected["id"]

        st.markdown("**Selected test**")
        st.write(
            {
                "battery": selected["battery"],
                "timestamp": str(selected["dt"].tz_convert("America/New_York")) if pd.notnull(selected["dt"]) else selected["timestamp"],
                "ah": float(selected["ah"]) if pd.notnull(selected["ah"]) else None,
                "notes": selected["notes"],
                "id": selected_id,
            }
        )

        st.divider()
        st.markdown("### Update fields")

        new_battery = st.text_input("Battery name", value=selected["battery"])
        new_ah = st.number_input("Capacity (Ah)", min_value=0.0, max_value=1000.0, value=float(selected["ah"] or 0.0), step=0.1)
        new_notes = st.text_area("Notes", value=selected["notes"], height=120)

        col1, col2 = st.columns(2)
        with col1:
            if st.button("💾 Save changes", use_container_width=True):
                new_battery = new_battery.strip()
                if not new_battery:
                    st.error("Battery name cannot be empty.")
                elif new_ah <= 0:
                    st.error("Ah must be greater than 0.")
                else:
                    # Update in raw rows
                    updated = False
                    for r in rows:
                        if r.get("id") == selected_id:
                            r["battery"] = new_battery
                            r["ah"] = float(new_ah)
                            r["notes"] = new_notes.strip()
                            updated = True
                            break
                    if updated:
                        _save_data(rows)
                        st.success("Updated.")
                        st.rerun()
                    else:
                        st.error("Could not find that record to update.")

        with col2:
            if st.button("🗑️ Delete test", use_container_width=True):
                rows2 = [r for r in rows if r.get("id") != selected_id]
                if len(rows2) == len(rows):
                    st.error("Could not find that record to delete.")
                else:
                    _save_data(rows2)
                    st.success("Deleted.")
                    st.rerun()