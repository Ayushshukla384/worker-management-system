
import streamlit as st
import sqlite3
import pandas as pd
from datetime import date, datetime

DB_PATH = "workers.db"

# ---------- Database helpers ----------
def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS workers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            role TEXT,
            daily_salary REAL NOT NULL CHECK(daily_salary >= 0)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            worker_id INTEGER NOT NULL,
            work_date TEXT NOT NULL,     -- YYYY-MM-DD
            status TEXT NOT NULL CHECK(status IN ('Present','Absent')),
            UNIQUE(worker_id, work_date),
            FOREIGN KEY(worker_id) REFERENCES workers(id) ON DELETE CASCADE
        )
    """)
    conn.commit()
    conn.close()

@st.cache_data(show_spinner=False)
def list_workers():
    conn = get_conn()
    df = pd.read_sql_query("SELECT id, name, role, daily_salary FROM workers ORDER BY name", conn)
    conn.close()
    return df

def add_worker(name, role, daily_salary):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("INSERT INTO workers (name, role, daily_salary) VALUES (?, ?, ?)", (name.strip(), role.strip() if role else None, daily_salary))
    conn.commit()
    conn.close()
    list_workers.clear()

def update_worker(worker_id, name, role, daily_salary):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE workers SET name=?, role=?, daily_salary=? WHERE id=?", (name, role, daily_salary, worker_id))
    conn.commit()
    conn.close()
    list_workers.clear()

def delete_worker(worker_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM workers WHERE id=?", (worker_id,))
    conn.commit()
    conn.close()
    list_workers.clear()

def set_attendance(work_date, statuses):
    """statuses is dict {worker_id: 'Present'|'Absent'}"""
    conn = get_conn()
    cur = conn.cursor()
    for wid, status in statuses.items():
        try:
            cur.execute(
                "INSERT INTO attendance (worker_id, work_date, status) VALUES (?, ?, ?) ON CONFLICT(worker_id, work_date) DO UPDATE SET status=excluded.status",
                (wid, work_date, status),
            )
        except sqlite3.Error as e:
            st.error(f"DB error for worker {wid}: {e}")
    conn.commit()
    conn.close()

def get_attendance_for_date(work_date):
    conn = get_conn()
    df = pd.read_sql_query("""
        SELECT w.id, w.name, w.role, w.daily_salary, COALESCE(a.status,'Absent') AS status
        FROM workers w
        LEFT JOIN attendance a
          ON a.worker_id = w.id AND a.work_date = ?
        ORDER BY w.name
    """, conn, params=(work_date,))
    conn.close()
    return df

def monthly_payroll(year, month):
    month_str = f"{year:04d}-{month:02d}"
    conn = get_conn()
    df = pd.read_sql_query(f"""
        SELECT w.id, w.name, w.role, w.daily_salary,
               SUM(CASE WHEN a.status='Present' THEN 1 ELSE 0 END) AS present_days,
               (SUM(CASE WHEN a.status='Present' THEN 1 ELSE 0 END) * w.daily_salary) AS monthly_salary
        FROM workers w
        LEFT JOIN attendance a
          ON a.worker_id = w.id AND substr(a.work_date,1,7) = ?
        GROUP BY w.id, w.name, w.role, w.daily_salary
        ORDER BY w.name
    """, conn, params=(month_str,))
    conn.close()
    return df

def attendance_report(start_date, end_date):
    conn = get_conn()
    df = pd.read_sql_query("""
        SELECT w.name, a.work_date, a.status
        FROM attendance a
        JOIN workers w ON w.id = a.worker_id
        WHERE a.work_date BETWEEN ? AND ?
        ORDER BY a.work_date DESC, w.name
    """, conn, params=(start_date, end_date))
    conn.close()
    return df

# ---------- UI ----------
st.set_page_config(page_title="Worker Management & Payroll", page_icon="🗂️", layout="wide")
st.title("🗂️ Worker Management & Payroll")
st.caption("Mark attendance, store daily wages, and auto-calculate monthly salary. Uses a local SQLite database (workers.db).")

init_db()

tabs = st.tabs(["➕ Add / Manage Workers", "🗓️ Mark Attendance", "📅 Monthly Payroll", "📈 Reports & Export"])

# --- Add / Manage Workers ---
with tabs[0]:
    st.subheader("Add a Worker")
    with st.form("add_worker_form", clear_on_submit=True):
        col1, col2, col3 = st.columns([3,2,2])
        with col1:
            name = st.text_input("Full name *")
        with col2:
            role = st.text_input("Role / Designation")
        with col3:
            daily_salary = st.number_input("Daily salary (₹) *", min_value=0.0, step=50.0, value=500.0, format="%.2f")
        submitted = st.form_submit_button("Add Worker")
        if submitted:
            if not name.strip():
                st.error("Name is required.")
            else:
                add_worker(name, role, float(daily_salary))
                st.success(f"Added worker: {name}")
    st.divider()

    st.subheader("All Workers")
    workers_df = list_workers()
    if workers_df.empty:
        st.info("No workers yet. Add your first worker above.")
    else:
        st.dataframe(workers_df, use_container_width=True, hide_index=True)
        st.caption("Tip: Use the 'Edit selected worker' panel below to correct names, roles, or salary.")

        worker_map = {f"{row['name']} ({row['role']})" if row['role'] else row['name']: int(row['id']) for _, row in workers_df.iterrows()}
        with st.expander("✏️ Edit / Delete a Worker"):
            selected_label = st.selectbox("Select worker", options=list(worker_map.keys()))
            wid = worker_map[selected_label]
            wrow = workers_df[workers_df['id']==wid].iloc[0]
            new_name = st.text_input("Name", value=wrow['name'])
            new_role = st.text_input("Role", value=wrow['role'] if pd.notna(wrow['role']) else "")
            new_salary = st.number_input("Daily salary (₹)", min_value=0.0, value=float(wrow['daily_salary']), step=50.0, format="%.2f")
            colA, colB = st.columns(2)
            if colA.button("Save changes"):
                update_worker(wid, new_name, new_role, float(new_salary))
                st.success("Worker updated. Refreshing list...")
                st.rerun()
            if colB.button("Delete worker", type="secondary"):
                delete_worker(wid)
                st.warning("Worker deleted.")
                st.rerun()

# --- Mark Attendance ---
with tabs[1]:
    st.subheader("Mark Attendance")
    today = date.today()
    work_date = st.date_input("Work date", value=today)
    work_date_str = work_date.strftime("%Y-%m-%d")
    att_df = get_attendance_for_date(work_date_str)
    if att_df.empty:
        st.info("No workers to mark. Please add workers first.")
    else:
        st.caption("Set status for each worker, then click **Save attendance**.")
        status_options = {}
        for _, row in att_df.iterrows():
            key = f"status_{row['id']}"
            default_status = row['status'] if row['status'] in ("Present","Absent") else "Absent"
            status = st.selectbox(f"{row['name']} ({row['role']}) — ₹{row['daily_salary']:.2f}/day", ["Present","Absent"], index=0 if default_status=="Present" else 1, key=key)
            status_options[int(row['id'])] = status
        if st.button("💾 Save attendance"):
            set_attendance(work_date_str, status_options)
            st.success(f"Attendance saved for {work_date_str}.")

# --- Monthly Payroll ---
with tabs[2]:
    st.subheader("Monthly Payroll")
    today = date.today()
    col1, col2 = st.columns(2)
    with col1:
        month = st.selectbox("Month", list(range(1,13)), index=today.month-1, format_func=lambda m: date(2000, m, 1).strftime("%B"))
    with col2:
        year = st.number_input("Year", min_value=2000, max_value=2100, value=today.year, step=1)
    payroll_df = monthly_payroll(int(year), int(month))
    if payroll_df.empty:
        st.info("No workers or no attendance for this month.")
    else:
        payroll_df["monthly_salary"] = payroll_df["monthly_salary"].fillna(0).round(2)
        payroll_df["present_days"] = payroll_df["present_days"].fillna(0).astype(int)
        total_payout = payroll_df["monthly_salary"].sum()
        st.metric("Total payout (₹)", f"{total_payout:,.2f}")
        st.dataframe(payroll_df[["name","role","daily_salary","present_days","monthly_salary"]], use_container_width=True, hide_index=True)
        csv = payroll_df.to_csv(index=False).encode("utf-8")
        st.download_button("⬇️ Download payroll CSV", data=csv, file_name=f"payroll_{int(year)}_{int(month):02d}.csv", mime="text/csv")

# --- Reports & Export ---
with tabs[3]:
    st.subheader("Attendance Report")
    col1, col2 = st.columns(2)
    with col1:
        start = st.date_input("Start date", value=date.today().replace(day=1))
    with col2:
        end = st.date_input("End date", value=date.today())
    if start > end:
        st.error("Start date must be on or before end date.")
    else:
        rep = attendance_report(start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))
        if rep.empty:
            st.info("No attendance records in the selected range.")
        else:
            st.dataframe(rep, use_container_width=True, hide_index=True)
            csv = rep.to_csv(index=False).encode("utf-8")
            st.download_button("⬇️ Download attendance CSV", data=csv, file_name=f"attendance_{start}_{end}.csv", mime="text/csv")

st.divider()
st.caption("Made with ❤️ in Streamlit + SQLite. Tip: Back up 'workers.db' to keep your records safe.")
