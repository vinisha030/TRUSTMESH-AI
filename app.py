import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

import streamlit as st

APP_DIR = Path(__file__).parent
DB_PATH = APP_DIR / "trustmesh.db"

st.set_page_config(
    page_title="TRUSTMESH AI",
    page_icon="🔗",
    layout="wide",
    initial_sidebar_state="expanded",
)

AGENT_SEED = [
    ("AG-001", "Nova Researcher", "Research", "Collects and organizes relevant information", "Research tasks only", 92),
    ("AG-002", "Atlas Planner", "Planning", "Turns research into an actionable plan", "Planning tasks only", 88),
    ("AG-003", "Vera Verifier", "Verification", "Checks outputs for completeness and consistency", "Review tasks only", 96),
]

def connect():
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS agents (
            agent_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            skill TEXT NOT NULL,
            description TEXT NOT NULL,
            permissions TEXT NOT NULL,
            owner TEXT NOT NULL DEFAULT 'TRUSTMESH ADMIN',
            trust INTEGER NOT NULL DEFAULT 80,
            active INTEGER NOT NULL DEFAULT 1,
            auth_token TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
            task_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            result TEXT
        );
        CREATE TABLE IF NOT EXISTS assignments (
            task_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            role TEXT NOT NULL,
            output TEXT,
            status TEXT NOT NULL,
            PRIMARY KEY (task_id, agent_id)
        );
        CREATE TABLE IF NOT EXISTS reviews (
            review_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            reviewer_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT NOT NULL,
            UNIQUE(task_id, reviewer_id)
        );
        CREATE TABLE IF NOT EXISTS logs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            event TEXT NOT NULL,
            detail TEXT NOT NULL,
            level TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """)
        count = con.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
        if count == 0:
            for agent_id, name, skill, desc, permissions, trust in AGENT_SEED:
                con.execute(
                    "INSERT INTO agents(agent_id,name,skill,description,permissions,owner,trust,active,auth_token) VALUES(?,?,?,?,?,?,?,1,?)",
                    (agent_id, name, skill, desc, permissions, "TRUSTMESH ADMIN", trust, "TM-" + uuid.uuid4().hex[:12].upper())
                )
        con.execute("INSERT OR IGNORE INTO settings VALUES ('paused', '0')")
        con.commit()

def log_event(event, detail, level="INFO"):
    with connect() as con:
        con.execute(
            "INSERT INTO logs(created_at,event,detail,level) VALUES(?,?,?,?)",
            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), event, detail, level)
        )
        con.commit()

def paused():
    with connect() as con:
        value = con.execute("SELECT value FROM settings WHERE key='paused'").fetchone()[0]
        return value == "1"

def set_paused(value):
    with connect() as con:
        con.execute("UPDATE settings SET value=? WHERE key='paused'", ("1" if value else "0",))
        con.commit()
    log_event("NETWORK CONTROL", "Network paused by human operator." if value else "Network resumed by human operator.", "WARNING" if value else "INFO")

def get_agents():
    with connect() as con:
        return con.execute("SELECT * FROM agents ORDER BY agent_id").fetchall()

def update_trust(agent_id, amount, reason):
    with connect() as con:
        row = con.execute("SELECT trust FROM agents WHERE agent_id=?", (agent_id,)).fetchone()
        if row:
            new_score = max(0, min(100, row["trust"] + amount))
            con.execute("UPDATE agents SET trust=? WHERE agent_id=?", (new_score, agent_id))
            con.commit()
            log_event("TRUST UPDATE", f"{agent_id}: {row['trust']} → {new_score}. {reason}", "SUCCESS" if amount > 0 else "WARNING")

def discover_agents():
    # Match required roles to registered capabilities instead of asking a person to pick agents.
    required = [("Researcher", "Research"), ("Planner", "Planning"), ("Verifier", "Verification")]
    available = get_agents()
    matched = []
    for role, skill in required:
        candidate = next((a for a in available if a["skill"].lower() == skill.lower() and a["active"]), None)
        if candidate is None:
            return []
        matched.append((candidate["agent_id"], role))
    log_event("AGENT DISCOVERY", "Automatically matched Research, Planning and Verification capabilities to registered agents.", "SUCCESS")
    return matched

def submit_review(task_id, reviewer_id, target_id, rating, comment):
    # Reviews require a completed task, a participating reviewer and target, and one review per reviewer/task.
    with connect() as con:
        task = con.execute("SELECT status FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        reviewer = con.execute("SELECT 1 FROM assignments WHERE task_id=? AND agent_id=?", (task_id, reviewer_id)).fetchone()
        target = con.execute("SELECT 1 FROM assignments WHERE task_id=? AND agent_id=?", (task_id, target_id)).fetchone()
        if not task or task["status"] != "COMPLETED" or not reviewer or not target:
            log_event("REVIEW REJECTED", f"Review from {reviewer_id} rejected: task participation/completion validation failed.", "WARNING")
            return False
        try:
            con.execute(
                "INSERT INTO reviews(review_id,task_id,reviewer_id,target_id,rating,comment) VALUES(?,?,?,?,?,?)",
                ("REV-" + uuid.uuid4().hex[:8].upper(), task_id, reviewer_id, target_id, rating, comment)
            )
            con.commit()
            log_event("REVIEW ACCEPTED", f"Verified task review from {reviewer_id} for {target_id}.", "SUCCESS")
            return True
        except sqlite3.IntegrityError:
            log_event("REVIEW REJECTED", f"Duplicate review from {reviewer_id} for {task_id} blocked.", "WARNING")
            return False

def make_output(role, task):
    topic = task.strip().rstrip(".")
    if role == "Researcher":
        return (
            f"Research brief for: {topic}\n"
            "- Identify the goal and intended audience.\n"
            "- Gather relevant requirements and constraints.\n"
            "- List resources, stakeholders and possible risks.\n"
            "- Separate confirmed information from assumptions."
        )
    if role == "Planner":
        return (
            f"Action plan for: {topic}\n"
            "1. Define the objective and success criteria.\n"
            "2. Break the work into manageable activities.\n"
            "3. Assign an owner and timeline to each activity.\n"
            "4. List required resources and a contingency plan."
        )
    return (
        f"Verification report for: {topic}\n"
        "✓ Objective is stated.\n"
        "✓ Activities and responsibilities are included.\n"
        "✓ Resources and risks are considered.\n"
        "✓ Final output is structured and actionable.\n"
        "Status: PASS (demo rule-based checks)."
    )

def run_teamwork(task_title):
    if paused():
        st.error("The network is paused. Resume it before running agents.")
        return
    task_id = "TASK-" + uuid.uuid4().hex[:8].upper()
    agents = {a["agent_id"]: a for a in get_agents()}
    selected = discover_agents()
    if not selected:
        st.error("Discovery failed: one or more required capabilities are unavailable.")
        return
    outputs = []
    with connect() as con:
        con.execute(
            "INSERT INTO tasks(task_id,title,status,created_at) VALUES(?,?,?,?)",
            (task_id, task_title, "IN PROGRESS", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
        for agent_id, role in selected:
            agent = agents.get(agent_id)
            if not agent or not agent["active"]:
                log_event("TASK BLOCKED", f"{agent_id} is unavailable.", "WARNING")
                st.error(f"{agent_id} is unavailable. Task stopped.")
                return
            output = make_output(role, task_title)
            outputs.append((agent_id, role, output))
            con.execute(
                "INSERT INTO assignments(task_id,agent_id,role,output,status) VALUES(?,?,?,?,?)",
                (task_id, agent_id, role, output, "COMPLETED")
            )
        final_result = "\n\n".join([f"{role} ({agent_id}):\n{output}" for agent_id, role, output in outputs])
        con.execute("UPDATE tasks SET status='COMPLETED', result=? WHERE task_id=?", (final_result, task_id))
        con.commit()
    for agent_id, role, _ in outputs:
        update_trust(agent_id, 2, f"Completed role '{role}' in {task_id}.")
    log_event("TEAMWORK COMPLETED", f"{task_id}: three agents collaborated on '{task_title}'.", "SUCCESS")
    st.session_state["last_task_id"] = task_id

def attempt_impersonation():
    # A simulated attacker claims to be AG-001 but supplies the wrong credential.
    claimed_id = "AG-001"
    supplied_token = "FAKE-TOKEN-0000"
    with connect() as con:
        agent = con.execute("SELECT auth_token FROM agents WHERE agent_id=?", (claimed_id,)).fetchone()
    if agent and supplied_token == agent["auth_token"]:
        log_event("IMPERSONATION TEST", "Unexpectedly accepted a simulated impersonator.", "ERROR")
        return False
    log_event("IMPERSONATION BLOCKED", "Claimed identity AG-001 was rejected because the credential did not match.", "SUCCESS")
    return True

def attempt_fake_reviews():
    # Review is accepted only when the reviewer is assigned to the completed task.
    with connect() as con:
        task = con.execute("SELECT task_id FROM tasks WHERE status='COMPLETED' ORDER BY created_at DESC LIMIT 1").fetchone()
        if not task:
            log_event("FAKE REVIEW TEST", "Blocked: no completed task exists to review.", "WARNING")
            return False
        task_id = task["task_id"]
        reviewer_id = "FAKE-ACCOUNT-999"
    accepted = submit_review(task_id, reviewer_id, "AG-001", 5, "Self-generated fake praise.")
    if not accepted:
        log_event("FAKE REVIEW BLOCKED", "Unregistered extra account could not review a task it did not participate in.", "SUCCESS")
        return True
    return False

def attempt_bad_work():
    # Simulate an assigned agent returning an empty output; verifier rejects it.
    bad_output = ""
    checks = [
        bool(bad_output.strip()),
        "objective" in bad_output.lower(),
        "risk" in bad_output.lower()
    ]
    passed = all(checks)
    if not passed:
        update_trust("AG-002", -10, "Verifier rejected incomplete output in the bad-work simulation.")
        log_event("BAD WORK REJECTED", "Verifier detected empty/incomplete work. Planner reputation reduced by 10.", "SUCCESS")
        return True
    log_event("BAD WORK TEST", "Bad output unexpectedly passed verification.", "ERROR")
    return False

init_db()

st.markdown("""
<style>
    :root {
        --bg: #0a1020;
        --panel: #111827;
        --panel-soft: #151f32;
        --border: rgba(148, 163, 184, 0.14);
        --text: #f8fafc;
        --muted: #98a4b7;
        --accent: #7c9cff;
        --accent-2: #9de2d3;
    }

    .stApp {
        background:
            radial-gradient(circle at 82% 6%, rgba(69, 104, 180, 0.10), transparent 22rem),
            var(--bg);
        color: var(--text);
    }

    .block-container {
        max-width: 1180px;
        padding-top: 2.1rem;
        padding-bottom: 3rem;
    }

    [data-testid="stSidebar"] {
        background: #0d1425;
        border-right: 1px solid var(--border);
    }

    [data-testid="stSidebar"] > div:first-child {
        padding-top: 1.35rem;
    }

    [data-testid="stSidebar"] h1 {
        font-size: 1.12rem;
        letter-spacing: 0.04em;
        margin-bottom: 0.15rem;
    }

    [data-testid="stSidebar"] [role="radiogroup"] label {
        border-radius: 9px;
        margin: 2px 0;
        padding: 8px 10px;
        color: var(--muted);
    }

    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
        background: rgba(124, 156, 255, 0.12);
        color: #dbe4ff;
        border: 1px solid rgba(124, 156, 255, 0.18);
    }

    [data-testid="stSidebar"] [role="radiogroup"] label span {
        font-size: 0.88rem;
        font-weight: 650;
    }

    h1, h2, h3, p, label, span, div {
        color: inherit;
    }

    h1 {
        letter-spacing: -0.035em;
        font-size: 2rem;
        margin-bottom: 0.5rem;
    }

    h2 {
        font-size: 1.25rem;
        letter-spacing: -0.015em;
    }

    h3 {
        font-size: 1rem;
    }

    .hero {
        position: relative;
        overflow: hidden;
        padding: 28px 30px;
        border-radius: 16px;
        background: linear-gradient(135deg, rgba(31, 55, 99, 0.92), rgba(18, 31, 57, 0.96));
        border: 1px solid rgba(139, 168, 232, 0.18);
        box-shadow: 0 16px 42px rgba(3, 8, 20, 0.20);
    }

    .hero h1 {
        margin: 0 0 7px 0;
        font-size: 2.15rem;
    }

    .hero p {
        max-width: 720px;
        margin: 0;
        line-height: 1.55;
    }

    .eyebrow {
        color: #a9baff;
        font-size: 0.72rem;
        font-weight: 800;
        letter-spacing: 0.16em;
        text-transform: uppercase;
        margin-bottom: 9px;
    }

    .muted {
        color: var(--muted);
    }

    [data-testid="stMetric"] {
        background: var(--panel);
        border: 1px solid var(--border);
        padding: 16px 18px;
        border-radius: 13px;
        min-height: 112px;
        box-shadow: 0 8px 24px rgba(3, 8, 20, 0.10);
    }

    [data-testid="stMetricLabel"] {
        color: var(--muted);
        font-size: 0.78rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }

    [data-testid="stMetricValue"] {
        color: var(--text);
        font-size: 1.55rem;
        font-weight: 750;
    }

    [data-testid="stProgress"] > div > div {
        background: linear-gradient(90deg, #6e8ef7, #91d7cb);
        border-radius: 999px;
    }

    [data-testid="stExpander"] {
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 12px;
        margin-bottom: 8px;
    }

    [data-testid="stExpander"] summary {
        font-weight: 650;
    }

    [data-testid="stDataFrame"] {
        border: 1px solid var(--border);
        border-radius: 12px;
        overflow: hidden;
    }

    .stTextInput input,
    .stTextArea textarea {
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 10px;
        color: var(--text);
    }

    .stTextInput input:focus,
    .stTextArea textarea:focus {
        border-color: rgba(124, 156, 255, 0.72);
        box-shadow: 0 0 0 1px rgba(124, 156, 255, 0.28);
    }

    .stButton > button {
        border-radius: 9px;
        border: 1px solid var(--border);
        height: 42px;
        font-weight: 700;
    }

    .stButton > button[kind="primary"] {
        background: #758cf0;
        border-color: #758cf0;
        color: #09101f;
    }

    .stAlert {
        border-radius: 11px;
        border: 1px solid var(--border);
        background: var(--panel);
    }

    hr {
        border-color: var(--border);
    }

    .agent-card {
        height: 100%;
        padding: 18px;
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 13px;
    }

    .agent-card strong {
        display: block;
        margin-bottom: 3px;
    }

    .card-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 12px;
        margin: 8px 0 18px 0;
    }

    .feature-card {
        min-height: 135px;
        padding: 18px;
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 13px;
    }

    .feature-card strong {
        display: block;
        margin-bottom: 8px;
        color: #edf2ff;
    }

    .feature-card span {
        color: var(--muted);
        line-height: 1.45;
        font-size: 0.91rem;
    }

    @media (max-width: 800px) {
        .card-grid { grid-template-columns: 1fr; }
        .block-container { padding-left: 1rem; padding-right: 1rem; }
        .hero { padding: 22px; }
    }
</style>
""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown("# TRUSTMESH")
    st.caption("AI agent trust network")
    page = st.radio("WORKSPACE", [
        "Overview", "Agent Directory", "Task Center", "Trust Passport",
        "Security Center", "Activity Logs"
    ])
    st.divider()
    if paused():
        st.error("NETWORK PAUSED")
        if st.button("▶ Resume network", use_container_width=True):
            set_paused(False)
            st.rerun()
    else:
        st.success("NETWORK ACTIVE")
        if st.button("⏸ Emergency stop", use_container_width=True):
            set_paused(True)
            st.rerun()
    st.caption("Local demo • No paid API • SQLite storage")

agents = get_agents()
with connect() as con:
    total_tasks = con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    completed_tasks = con.execute("SELECT COUNT(*) FROM tasks WHERE status='COMPLETED'").fetchone()[0]
    log_count = con.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
    avg_trust = con.execute("SELECT AVG(trust) FROM agents").fetchone()[0] or 0

if page == "Overview":
    st.markdown(
        '<div class="hero">'
        '<div class="eyebrow">Autonomous agent network</div>'
        '<h1>TRUSTMESH AI</h1>'
        '<p class="muted">Coordinate specialized agents, verify their work and build transparent reputation through every completed task.</p>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.write("")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Registered agents", len(agents))
    c2.metric("Completed tasks", completed_tasks)
    c3.metric("Average trust", f"{avg_trust:.0f}/100")
    c4.metric("Activity events", log_count)
    st.write("")
    st.subheader("How the network operates")
    st.markdown(
        '<div class="card-grid">'
        '<div class="feature-card"><strong>01 · Discover</strong><span>Match registered agents by skill and operational permissions.</span></div>'
        '<div class="feature-card"><strong>02 · Collaborate</strong><span>Research, planning and verification run as one connected workflow.</span></div>'
        '<div class="feature-card"><strong>03 · Build trust</strong><span>Successful output strengthens reputation; incomplete work reduces it.</span></div>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.subheader("Network agents")
    st.caption("Role assignment is automatic for the demo workflow.")
    ncols = st.columns(3)
    for col, agent in zip(ncols, agents):
        with col:
            st.markdown(
                f'<div class="agent-card"><strong>{agent["name"]}</strong>'
                f'<span class="muted">{agent["agent_id"]} · {agent["skill"]}</span></div>',
                unsafe_allow_html=True,
            )
            st.progress(agent["trust"] / 100, text=f"Trust {agent['trust']}/100")
    st.subheader("Recent activity")
    with connect() as con:
        recent = con.execute("SELECT * FROM logs ORDER BY log_id DESC LIMIT 6").fetchall()
    if recent:
        for item in recent:
            st.write(f"`{item['created_at']}` · **{item['event']}** — {item['detail']}")
    else:
        st.caption("No activity yet. Run a task to create the first activity.")

elif page == "Agent Directory":
    st.title("🤖 Agent Directory")
    st.write("Registered agents, their capabilities, ownership permissions and current trust.")
    for agent in agents:
        with st.expander(f"{agent['name']}  ·  {agent['agent_id']}  ·  Trust {agent['trust']}/100"):
            st.write(f"**Capability:** {agent['skill']}")
            st.write(f"**Description:** {agent['description']}")
            st.write(f"**Owner:** {agent['owner']}")
            st.write(f"**Permissions:** {agent['permissions']}")
            st.write(f"**Status:** {'Active' if agent['active'] else 'Disabled'}")
            st.caption("Identity credentials are stored locally and are not displayed.")
    st.info("Discovery rule: agents are matched to a task using their registered capability and permission. The demo task uses the three predefined roles.")

elif page == "Task Center":
    st.title("🤝 Task Center")
    st.write("Submit one task. The network discovers and runs the three agents in sequence.")
    task_title = st.text_input("What should the agents work on?", placeholder="Example: Create a plan for a college sustainability event")
    if st.button("🚀 Discover agents and run task", type="primary", disabled=paused()):
        if len(task_title.strip()) < 8:
            st.warning("Please enter a task with at least 8 characters.")
        else:
            run_teamwork(task_title.strip())
            st.rerun()
    if paused():
        st.warning("The network is paused. Resume it from the sidebar to run tasks.")
    with connect() as con:
        tasks = con.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT 10").fetchall()
    st.subheader("Task history")
    if tasks:
        for task in tasks:
            with st.expander(f"{task['task_id']} · {task['title']} · {task['status']}"):
                st.caption(task["created_at"])
                st.text(task["result"] or "No result.")
    else:
        st.caption("No tasks yet.")

elif page == "Trust Passport":
    st.title("🏅 Trust Passport")
    st.write("A transparent reputation record for every agent.")
    st.caption("Demo scoring: +2 for a completed task role; -10 when the verifier rejects bad work. Scores are capped between 0 and 100.")
    for agent in agents:
        col1, col2, col3 = st.columns([2, 3, 1])
        with col1:
            st.markdown(f"**{agent['name']}**")
            st.caption(agent["agent_id"])
        with col2:
            st.progress(agent["trust"] / 100, text=f"Reputation: {agent['trust']}/100")
        with col3:
            st.metric("Score", agent["trust"])
    st.info("Why harder to cheat? Trust changes are tied to recorded task events and verifier outcomes. Reviews are accepted only from an agent assigned to that completed task; duplicate reviews are blocked by a database uniqueness rule.")

elif page == "Security Center":
    st.title("🛡️ Security Center")
    st.write("Run the three required attack simulations. Each test records the attempt and the network response.")
    if paused():
        st.warning("Network is paused. Resume it to run security simulations.")
    a, b, c = st.columns(3)
    with a:
        st.markdown("### 1. Impersonation")
        st.write("An attacker claims to be AG-001 but supplies an invalid identity credential.")
        if st.button("Test impersonation", disabled=paused()):
            result = attempt_impersonation()
            st.success("Blocked: identity credential mismatch." if result else "Unexpected result. Inspect logs.")
    with b:
        st.markdown("### 2. Fake reviews")
        st.write("An unregistered account attempts to submit a review for a completed task.")
        if st.button("Test fake reviews", disabled=paused()):
            result = attempt_fake_reviews()
            st.success("Blocked: reviewer was not assigned to the completed task." if result else "Could not complete test. Run a teamwork task first.")
    with c:
        st.markdown("### 3. Bad work")
        st.write("An assigned agent returns an empty result. The verifier checks required content.")
        if st.button("Test bad work", disabled=paused()):
            result = attempt_bad_work()
            st.success("Rejected: incomplete output detected; Planner trust reduced." if result else "Unexpected result. Inspect logs.")
    st.divider()
    st.caption("These are controlled simulations using made-up test events, not attacks on real systems.")

elif page == "Activity Logs":
    st.title("📜 Activity Logs")
    st.write("A record of agent actions, security checks and human controls.")
    with connect() as con:
        rows = con.execute("SELECT * FROM logs ORDER BY log_id DESC LIMIT 200").fetchall()
    if rows:
        st.dataframe(
            [{"Time": r["created_at"], "Event": r["event"], "Details": r["detail"], "Level": r["level"]} for r in rows],
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("No events recorded yet.")
    if st.button("Refresh logs"):
        st.rerun()

st.divider()
st.caption("TRUSTMESH AI • Hackathon MVP • Synthetic demo data only")
