import streamlit as st
import pandas as pd
import requests
import os
import time
from datetime import datetime, timezone
import plotly.express as px

# Ensure app package is accessible if running from project root
import sys
sys.path.append(os.path.abspath(os.path.dirname(__file__)))

# Import backend modules for direct DB fallback mode
try:
    from app import database as db_ops
    from app import anti_cheat as ac_ops
    from app import matchmaker as mm_ops
    from app import config as app_config
    from app.database import SessionLocal, init_db
    from app.models import MatchSubmission
    BACKEND_MODULES_AVAILABLE = True
except ImportError as e:
    BACKEND_MODULES_AVAILABLE = False
    BACKEND_IMPORT_ERROR = str(e)

# Initialize page config
st.set_page_config(
    page_title="Game Ops Dashboard",
    page_icon="🎮",
    layout="wide"
)

# ----------------- DB Session Lifespan Helper (Direct DB Mode) -----------------
import contextlib
@contextlib.contextmanager
def get_db_session():
    if not BACKEND_MODULES_AVAILABLE:
        st.error(f"Backend modules not available: {BACKEND_IMPORT_ERROR}")
        yield None
        return
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ----------------- Hybrid Backend Client -----------------
class GameOpsClient:
    def __init__(self, mode, api_url):
        self.mode = mode  # "API" or "Direct Database"
        self.api_url = api_url.rstrip('/')

    def check_connection(self):
        """Returns (is_api_online, is_db_connected)"""
        api_online = False
        db_connected = False

        # 1. Test API
        try:
            r = requests.get(f"{self.api_url}/", timeout=1.5)
            if r.status_code == 200 and r.json().get("status") == "healthy":
                api_online = True
        except:
            api_online = False

        # 2. Test DB Connection
        if BACKEND_MODULES_AVAILABLE:
            try:
                db_ops.init_db()
                with get_db_session() as db:
                    if db:
                        db.query(db_ops.MatchRecord).first()
                        db_connected = True
            except:
                db_connected = False
        return api_online, db_connected

    def get_stats(self):
        if self.mode == "API":
            try:
                r = requests.get(f"{self.api_url}/api/stats")
                if r.status_code == 200:
                    return r.json()
            except Exception as e:
                st.error(f"API Connection Error: {e}")
        
        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    total_matches = db.query(db_ops.MatchRecord).count()
                    flagged_matches = db.query(db_ops.MatchRecord).filter(db_ops.MatchRecord.is_suspicious == True).count()
                    banned_players = db.query(db_ops.PlayerStatus).filter(db_ops.PlayerStatus.is_banned == True).count()
                    active_queue = db.query(db_ops.QueueRecord).count()
                    
                    from sqlalchemy import func
                    avg_ping_row = db.query(func.avg(db_ops.MatchRecord.ping)).scalar()
                    avg_ping = round(float(avg_ping_row), 1) if avg_ping_row is not None else 0.0
                    
                    top_score_row = db.query(func.max(db_ops.MatchRecord.score)).filter(db_ops.MatchRecord.is_suspicious == False).scalar()
                    top_score = int(top_score_row) if top_score_row is not None else 0

                    return {
                        "total_matches": total_matches,
                        "flagged_matches": flagged_matches,
                        "banned_players": banned_players,
                        "active_queue": active_queue,
                        "average_ping": avg_ping,
                        "top_score": top_score
                    }
        return {"total_matches": 0, "flagged_matches": 0, "banned_players": 0, "active_queue": 0, "average_ping": 0.0, "top_score": 0}

    def get_leaderboard(self, region=None):
        if self.mode == "API":
            try:
                params = {"region": region} if region else {}
                r = requests.get(f"{self.api_url}/api/leaderboard", params=params)
                if r.status_code == 200:
                    return r.json()
            except Exception as e:
                st.error(f"API Connection Error: {e}")

        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    items = db_ops.get_leaderboard(db, region=region)
                    return [item.model_dump() for item in items]
        return []

    def get_flagged(self):
        if self.mode == "API":
            try:
                r = requests.get(f"{self.api_url}/api/flagged")
                if r.status_code == 200:
                    return r.json()
            except Exception as e:
                st.error(f"API Connection Error: {e}")

        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    items = db_ops.get_flagged_matches(db)
                    return [item.model_dump() for item in items]
        return []

    def get_player_status(self, player_id):
        if self.mode == "API":
            try:
                r = requests.get(f"{self.api_url}/api/admin/players/{player_id}/status")
                if r.status_code == 200:
                    return r.json()
            except Exception as e:
                st.error(f"API Connection Error: {e}")

        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    return db_ops.get_player_status(db, player_id)
        return {"player_id": player_id, "is_banned": False, "is_whitelisted": False, "admin_notes": "", "updated_at": ""}

    def update_player_status(self, player_id, is_banned, is_whitelisted, admin_notes):
        if self.mode == "API":
            try:
                payload = {
                    "is_banned": is_banned,
                    "is_whitelisted": is_whitelisted,
                    "admin_notes": admin_notes
                }
                r = requests.post(f"{self.api_url}/api/admin/players/{player_id}/status", json=payload)
                if r.status_code == 200:
                    return r.json(), True
            except Exception as e:
                st.error(f"API Connection Error: {e}")
                return None, False

        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    res = db_ops.update_player_status(db, player_id, is_banned, is_whitelisted, admin_notes)
                    return res, True
        return None, False

    def join_matchmaking(self, player_id, region, device, ping):
        if self.mode == "API":
            try:
                payload = {
                    "player_id": player_id,
                    "region": region,
                    "device": device,
                    "ping": ping
                }
                r = requests.post(f"{self.api_url}/api/matchmaking/join", json=payload)
                if r.status_code == 200:
                    return r.json(), True
            except Exception as e:
                st.error(f"API Connection Error: {e}")
                return None, False

        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    db_ops.join_matchmaking_queue(db, player_id, region, device, ping)
                    return {"status": "joined", "player_id": player_id, "region": region}, True
        return None, False

    def get_matchmaking_queue(self):
        if self.mode == "API":
            try:
                r = requests.get(f"{self.api_url}/api/matchmaking/queue")
                if r.status_code == 200:
                    return r.json()
            except Exception as e:
                st.error(f"API Connection Error: {e}")

        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    raw_queue = db_ops.get_matchmaking_queue(db)
                    queue = []
                    for r in raw_queue:
                        mmr = db_ops.get_player_mmr(db, r["player_id"])
                        queue.append({
                            "player_id": r["player_id"],
                            "region": r["region"],
                            "device": r["device"],
                            "ping": r["ping"],
                            "skill_level": mmr,
                            "joined_at": r["joined_at"]
                        })
                    return queue
        return []

    def trigger_matchmaking(self):
        if self.mode == "API":
            try:
                r = requests.post(f"{self.api_url}/api/matchmaking/match")
                if r.status_code == 200:
                    return r.json(), True
            except Exception as e:
                st.error(f"API Connection Error: {e}")
                return None, False

        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    groups, remaining = mm_ops.run_matchmaking(db)
                    formed_groups = []
                    for g in groups:
                        players_list = []
                        for p in g.players:
                            players_list.append({
                                "player_id": p.player_id,
                                "region": p.region,
                                "device": p.device,
                                "ping": p.ping,
                                "skill_level": p.skill_level,
                                "joined_at": p.joined_at
                            })
                        formed_groups.append({
                            "group_id": g.group_id,
                            "region": g.region,
                            "players": players_list,
                            "average_ping": g.average_ping,
                            "average_skill": g.average_skill
                        })
                    return {
                        "status": "success",
                        "formed_groups_count": len(formed_groups),
                        "formed_groups": formed_groups,
                        "remaining_queue_count": len(remaining)
                    }, True
        return None, False

    def submit_score(self, player_id, match_id, region, device, ping, score, kills, deaths, match_duration):
        payload = {
            "player_id": player_id,
            "match_id": match_id,
            "region": region,
            "device": device,
            "ping": ping,
            "score": score,
            "kills": kills,
            "deaths": deaths,
            "match_duration_seconds": match_duration
        }

        if self.mode == "API":
            try:
                r = requests.post(f"{self.api_url}/api/scores", json=payload)
                if r.status_code in [200, 201]:
                    return r.json(), True
            except Exception as e:
                st.error(f"API Connection Error: {e}")
                return None, False

        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    submission = MatchSubmission(**payload)
                    is_suspicious, reasons = ac_ops.evaluate_match(submission)
                    record = db_ops.save_match_score(db, submission, is_suspicious, reasons)
                    return {
                        "status": "recorded",
                        "match_record_id": record["id"],
                        "is_suspicious": bool(record["is_suspicious"]),
                        "suspicion_reasons": record["suspicion_reasons"],
                        "data": record
                    }, True
        return None, False

    def reset_database(self):
        if self.mode == "API":
            try:
                r = requests.post(f"{self.api_url}/api/admin/reset")
                if r.status_code == 200:
                    return r.json(), True
            except Exception as e:
                st.error(f"API Connection Error: {e}")
                return None, False

        # Direct DB Fallback
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    db_ops.clear_all_data(db)
                    return {"status": "success", "message": "Database tables successfully cleared."}, True
        return None, False

    def get_raw_matches(self):
        if BACKEND_MODULES_AVAILABLE:
            with get_db_session() as db:
                if db:
                    rows = db.query(db_ops.MatchRecord).all()
                    data = []
                    for r in rows:
                        data.append({
                            "id": r.id,
                            "player_id": r.player_id,
                            "match_id": r.match_id,
                            "region": r.region,
                            "device": r.device,
                            "ping": r.ping,
                            "score": r.score,
                            "kills": r.kills,
                            "deaths": r.deaths,
                            "match_duration_seconds": r.match_duration_seconds,
                            "is_suspicious": r.is_suspicious,
                            "suspicion_reasons": r.suspicion_reasons,
                            "created_at": r.created_at
                        })
                    return data
        return []

# ----------------- Sidebar Setup & Controls -----------------
st.sidebar.title("🎮 Game Ops Dashboard")
st.sidebar.text("Dashboard Console v1.1")
st.sidebar.markdown("---")

st.sidebar.subheader("🔌 Gateway Settings")
api_endpoint_input = st.sidebar.text_input("FastAPI Endpoint URL", value="http://127.0.0.1:8000")

# Connection checks
temp_client = GameOpsClient("API", api_endpoint_input)
api_online, db_connected = temp_client.check_connection()

mode_options = []
if api_online:
    mode_options.append("API")
if BACKEND_MODULES_AVAILABLE:
    mode_options.append("Direct Database")

if not mode_options:
    st.sidebar.warning("⚠️ No backend access detected!")
    connection_mode = st.sidebar.selectbox("Gateway Mode", ["Direct Database"] if BACKEND_MODULES_AVAILABLE else ["API"])
else:
    default_idx = 0 if api_online else (1 if "Direct Database" in mode_options else 0)
    connection_mode = st.sidebar.selectbox("Gateway Mode", mode_options, index=default_idx)

client = GameOpsClient(connection_mode, api_endpoint_input)
api_online, db_connected = client.check_connection()

st.sidebar.subheader("🛰️ Connection Status")
st.sidebar.write(f"**API Status**: {'🟢 Online' if api_online else '🔴 Offline'}")
st.sidebar.write(f"**Database Status**: {'🟢 Connected' if db_connected else '🔴 Offline'}")
st.sidebar.markdown("---")

# Seeding Logic
def run_seeding(client):
    client.reset_database()
    seeding_matches = [
        {"player_id": "P_Viper", "match_id": "M_101", "region": "India", "device": "PC", "ping": 42, "score": 3500, "kills": 18, "deaths": 2, "match_duration": 480},
        {"player_id": "P_Viper", "match_id": "M_102", "region": "India", "device": "PC", "ping": 40, "score": 4100, "kills": 22, "deaths": 3, "match_duration": 500},
        {"player_id": "P_Raptor", "match_id": "M_103", "region": "India", "device": "PC", "ping": 50, "score": 2200, "kills": 10, "deaths": 4, "match_duration": 450},
        {"player_id": "P_Raptor", "match_id": "M_104", "region": "India", "device": "PC", "ping": 48, "score": 2500, "kills": 12, "deaths": 5, "match_duration": 460},
        {"player_id": "P_Storm", "match_id": "M_105", "region": "Europe", "device": "Console", "ping": 62, "score": 3100, "kills": 14, "deaths": 3, "match_duration": 420},
        {"player_id": "P_Storm", "match_id": "M_106", "region": "Europe", "device": "Console", "ping": 65, "score": 2900, "kills": 11, "deaths": 4, "match_duration": 410},
        {"player_id": "P_Llama", "match_id": "M_107", "region": "Europe", "device": "Android", "ping": 95, "score": 900, "kills": 2, "deaths": 8, "match_duration": 300},
        {"player_id": "P_Llama", "match_id": "M_108", "region": "Europe", "device": "Android", "ping": 88, "score": 1100, "kills": 4, "deaths": 7, "match_duration": 320},
        {"player_id": "P_Phoenix", "match_id": "M_109", "region": "SEA", "device": "iOS", "ping": 72, "score": 4500, "kills": 25, "deaths": 1, "match_duration": 470},
        {"player_id": "P_Phoenix", "match_id": "M_110", "region": "SEA", "device": "iOS", "ping": 70, "score": 3800, "kills": 17, "deaths": 2, "match_duration": 440},
        {"player_id": "P_Cipher", "match_id": "M_111", "region": "SEA", "device": "PC", "ping": 85, "score": 2800, "kills": 13, "deaths": 6, "match_duration": 450},
        
        {"player_id": "QueuePlayer_1", "match_id": "MQ_1", "region": "India", "device": "PC", "ping": 45, "score": 2000, "kills": 8, "deaths": 4, "match_duration": 400},
        {"player_id": "QueuePlayer_2", "match_id": "MQ_2", "region": "India", "device": "PC", "ping": 48, "score": 2400, "kills": 10, "deaths": 3, "match_duration": 400},
        {"player_id": "QueuePlayer_3", "match_id": "MQ_3", "region": "India", "device": "Android", "ping": 52, "score": 1800, "kills": 7, "deaths": 5, "match_duration": 400},
        {"player_id": "QueuePlayer_4", "match_id": "MQ_4", "region": "India", "device": "Android", "ping": 50, "score": 2200, "kills": 9, "deaths": 4, "match_duration": 400},
        
        {"player_id": "QueuePlayer_5", "match_id": "MQ_5", "region": "Europe", "device": "PC", "ping": 70, "score": 3000, "kills": 15, "deaths": 3, "match_duration": 400},
        {"player_id": "QueuePlayer_6", "match_id": "MQ_6", "region": "Europe", "device": "Console", "ping": 75, "score": 2800, "kills": 13, "deaths": 4, "match_duration": 400},
        {"player_id": "QueuePlayer_7", "match_id": "MQ_7", "region": "Europe", "device": "PC", "ping": 68, "score": 3200, "kills": 17, "deaths": 2, "match_duration": 400},
        {"player_id": "QueuePlayer_8", "match_id": "MQ_8", "region": "Europe", "device": "Android", "ping": 85, "score": 1500, "kills": 5, "deaths": 6, "match_duration": 400},
    ]
    for m in seeding_matches:
        client.submit_score(
            m["player_id"], m["match_id"], m["region"], m["device"], 
            m["ping"], m["score"], m["kills"], m["deaths"], m["match_duration"]
        )

    suspicious_matches = [
        {"player_id": "Haxor_99", "match_id": "M_HACK_1", "region": "SEA", "device": "Android", "ping": 120, "score": 95000, "kills": 280, "deaths": 0, "match_duration": 55},
        {"player_id": "LagSwitch_God", "match_id": "M_HACK_2", "region": "Europe", "device": "PC", "ping": 450, "score": 4200, "kills": 26, "deaths": 0, "match_duration": 360},
        {"player_id": "SpeedRunner", "match_id": "M_HACK_3", "region": "India", "device": "PC", "ping": 38, "score": 6000, "kills": 38, "deaths": 0, "match_duration": 220},
    ]
    for m in suspicious_matches:
        client.submit_score(
            m["player_id"], m["match_id"], m["region"], m["device"], 
            m["ping"], m["score"], m["kills"], m["deaths"], m["match_duration"]
        )

    client.update_player_status("P_Phoenix", is_banned=False, is_whitelisted=True, admin_notes="Verified professional player.")
    client.update_player_status("Haxor_99", is_banned=True, is_whitelisted=False, admin_notes="Banned for aimbot heuristics.")

    queue_players = [
        {"player_id": "QueuePlayer_1", "region": "India", "device": "PC", "ping": 42},
        {"player_id": "QueuePlayer_2", "region": "India", "device": "PC", "ping": 45},
        {"player_id": "QueuePlayer_3", "region": "India", "device": "Android", "ping": 50},
        {"player_id": "QueuePlayer_4", "region": "India", "device": "Android", "ping": 48},
        {"player_id": "QueuePlayer_5", "region": "Europe", "device": "PC", "ping": 65},
        {"player_id": "QueuePlayer_6", "region": "Europe", "device": "Console", "ping": 70},
        {"player_id": "QueuePlayer_7", "region": "Europe", "device": "PC", "ping": 68},
        {"player_id": "QueuePlayer_8", "region": "Europe", "device": "Android", "ping": 82},
        {"player_id": "Haxor_99", "region": "SEA", "device": "Android", "ping": 92},
        {"player_id": "LagSwitch_God", "region": "Europe", "device": "PC", "ping": 420},
    ]
    for q in queue_players:
        client.join_matchmaking(q["player_id"], q["region"], q["device"], q["ping"])

    st.success("🎉 Seeded test data!")
    time.sleep(1.0)
    st.rerun()

st.sidebar.subheader("🛠️ Admin Panel")
if st.sidebar.button("🌱 Seed Mock Data"):
    run_seeding(client)

if st.sidebar.button("🛑 Wipe Database"):
    res, ok = client.reset_database()
    if ok:
        st.sidebar.success("Database wiped.")
        time.sleep(1.0)
        st.rerun()

st.sidebar.markdown("---")
st.sidebar.info("Rules:\n- Max Score/s: 50\n- Max Kills/s: 1.0\n- Max Kills: 80\n- High Ping: 300ms")

# ----------------- Main App Ingestion & Logic -----------------
st.title("🎮 Game Ops Dashboard")
st.caption("Simplified interface for monitoring event leaderboard, anti-cheat detection, and matchmaking.")

tab_stats, tab_leaderboard, tab_moderation, tab_matchmaking, tab_submit = st.tabs([
    "📊 Analytics Dashboard",
    "🏆 Fair Leaderboard",
    "🕵️ Anti-Cheat & Moderation",
    "🤝 Matchmaking Hub",
    "🎮 Submit Telemetry"
])

stats = client.get_stats()

# ----------------- Tab 1: Analytics Dashboard -----------------
with tab_stats:
    st.subheader("📊 Live Analytics Summary")
    
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Total Matches", stats['total_matches'])
    flagged_percent = (stats['flagged_matches'] / stats['total_matches'] * 100) if stats['total_matches'] > 0 else 0.0
    col2.metric("Flagged Matches", f"{stats['flagged_matches']} ({flagged_percent:.1f}%)")
    col3.metric("Banned Players", stats['banned_players'])
    col4.metric("In Queue", stats['active_queue'])
    col5.metric("Fair Top Score", stats['top_score'])

    raw_matches = client.get_raw_matches()
    if raw_matches:
        df = pd.DataFrame(raw_matches)
        
        st.subheader("📈 Performance Scatter Plot (Ping vs. Score)")
        fig = px.scatter(
            df,
            x="ping",
            y="score",
            color="is_suspicious",
            color_discrete_map={False: "#10b981", True: "#ef4444"},
            hover_data=["player_id", "kills", "deaths", "match_duration_seconds"],
            labels={"ping": "Ping (ms)", "score": "Score", "is_suspicious": "Flagged"},
            template="plotly_dark"
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("💡 No telemetry matches loaded. Click 'Seed Mock Data' in the sidebar to populate dashboard widgets!")

# ----------------- Tab 2: Fair Leaderboard -----------------
with tab_leaderboard:
    st.subheader("🏆 Leaderboard Rankings")
    
    col_reg, col_search = st.columns([1, 2])
    with col_reg:
        leaderboard_region = st.selectbox("Region Filter", ["All", "India", "SEA", "Europe"])
    with col_search:
        search_player = st.text_input("Player Search", "")

    region_filter = None if leaderboard_region == "All" else leaderboard_region
    leaderboard_data = client.get_leaderboard(region=region_filter)

    if leaderboard_data:
        ldf = pd.DataFrame(leaderboard_data)
        if search_player:
            ldf = ldf[ldf['player_id'].str.contains(search_player, case=False)]
            
        if not ldf.empty:
            ldf_display = ldf[['rank', 'player_id', 'region', 'device', 'score', 'kills', 'deaths', 'match_duration_seconds']]
            ldf_display.columns = ["Rank", "Player", "Region", "Device", "Score", "Kills", "Deaths", "Duration (s)"]
            st.dataframe(ldf_display, hide_index=True, use_container_width=True)
        else:
            st.warning("No players matching search results.")
    else:
        st.info("💡 Leaderboard is empty. Submit a score or seed mock data.")

# ----------------- Tab 3: Anti-Cheat & Moderation -----------------
with tab_moderation:
    st.subheader("🕵️ Anti-Cheat Moderation")
    
    m_col1, m_col2 = st.columns([2, 3])
    
    with m_col1:
        st.markdown("#### ⚙️ Player Status Override")
        mod_player_id = st.text_input("Search/Edit Player Status (ID)", value="Haxor_99").strip()
        
        if mod_player_id:
            status = client.get_player_status(mod_player_id)
            is_banned = st.checkbox("Banned Status", value=status.get("is_banned", False))
            is_whitelisted = st.checkbox("Whitelisted Status", value=status.get("is_whitelisted", False))
            admin_notes = st.text_area("Moderator Investigation Notes", value=status.get("admin_notes", ""))
            
            if st.button("Apply Status"):
                if is_banned and is_whitelisted:
                    st.error("Player cannot be whitelisted and banned simultaneously.")
                else:
                    _, success = client.update_player_status(mod_player_id, is_banned, is_whitelisted, admin_notes)
                    if success:
                        st.success(f"Updated status for '{mod_player_id}'.")
                        time.sleep(1.0)
                        st.rerun()
                    else:
                        st.error("Failed to update status.")

    with m_col2:
        st.markdown("#### 🚨 Flagged Suspicious Matches")
        flagged_data = client.get_flagged()
        if flagged_data:
            fdf = pd.DataFrame(flagged_data)
            for _, row in fdf.iterrows():
                is_admin = "[ADMIN BAN]" in row['suspicion_reasons']
                title = f"⚠️ Player: {row['player_id']} | Match: {row['match_id']}"
                body = (
                    f"Score: {row['score']} | Kills: {row['kills']} | Deaths: {row['deaths']} | "
                    f"Duration: {row['match_duration_seconds']}s | Ping: {row['ping']}ms\n\n"
                    f"Heuristic Alert: {row['suspicion_reasons']}"
                )
                if is_admin:
                    st.warning(f"**{title} (Admin Blocked)**\n\n{body}")
                else:
                    st.error(f"**{title}**\n\n{body}")
        else:
            st.success("✅ Clean Record: No suspicious logs registered.")

# ----------------- Tab 4: Matchmaking Hub -----------------
with tab_matchmaking:
    st.subheader("🤝 Matchmaking Sim Lobby")
    
    col_q1, col_q2 = st.columns([2, 3])
    
    with col_q1:
        st.markdown("#### 👥 Add Player to Queue")
        q_player_id = st.text_input("Matchmaking Player ID", value="P_Storm_Jr").strip()
        q_region = st.selectbox("Player Region", ["India", "SEA", "Europe"], key="mm_reg")
        q_device = st.selectbox("Player Device", ["PC", "Android", "iOS", "Console"], key="mm_dev")
        q_ping = st.slider("Connection Ping (ms)", min_value=5, max_value=600, value=45, key="mm_ping")
        
        if st.button("Queue Player"):
            if not q_player_id:
                st.error("Player ID cannot be empty.")
            else:
                _, success = client.join_matchmaking(q_player_id, q_region, q_device, q_ping)
                if success:
                    st.success(f"Player '{q_player_id}' added to queue.")
                    time.sleep(1.0)
                    st.rerun()

        st.markdown("---")
        st.markdown("#### 👥 Queued Players")
        queue_data = client.get_matchmaking_queue()
        if queue_data:
            qdf = pd.DataFrame(queue_data)
            st.write(f"Players Waiting: `{len(qdf)}`")
            st.dataframe(
                qdf[['player_id', 'region', 'device', 'ping', 'skill_level']],
                column_config={
                    "player_id": "Player ID",
                    "region": "Region",
                    "device": "Device",
                    "ping": "Ping (ms)",
                    "skill_level": "MMR (Avg Score)"
                },
                hide_index=True,
                use_container_width=True
            )
        else:
            st.info("No players waiting in queue.")

    with col_q2:
        st.markdown("#### ⚙️ Matchmaker Trigger")
        if st.button("🚀 Trigger Matchmaker Loop"):
            res, success = client.trigger_matchmaking()
            if success:
                st.write(f"Formed Lobbies: `{res.get('formed_groups_count')}`")
                st.write(f"Remaining Queued: `{res.get('remaining_queue_count')}`")
                
                groups = res.get("formed_groups", [])
                if groups:
                    for g in groups:
                        is_shadow = "_shadow_" in g['group_id']
                        lobby_title = f"🚨 SHADOW LOBBY ({g['region']})" if is_shadow else f"🎮 LOBBY ({g['region']})"
                        with st.expander(f"{lobby_title} | Avg Ping: {g['average_ping']:.1f}ms | Avg MMR: {g['average_skill']:.1f}"):
                            st.write(f"**Group ID:** `{g['group_id']}`")
                            gp_df = pd.DataFrame(g['players'])
                            st.dataframe(
                                gp_df[['player_id', 'device', 'ping', 'skill_level']],
                                column_config={
                                    "player_id": "Player",
                                    "device": "Device",
                                    "ping": "Ping (ms)",
                                    "skill_level": "MMR"
                                },
                                hide_index=True,
                                use_container_width=True
                            )
                else:
                    st.warning("No matchmaking lobbies formed (compatible players required).")
                
                if st.button("Refresh Waiting queue"):
                    st.rerun()

# ----------------- Tab 5: Telemetry Ingestor -----------------
with tab_submit:
    st.subheader("🎮 Submit Telemetry Score")
    
    with st.form("score_submission_form"):
        col_t1, col_t2, col_t3 = st.columns(3)
        with col_t1:
            sub_player_id = st.text_input("Player ID", value="P_Storm").strip()
            sub_match_id = st.text_input("Match ID", value="M_301").strip()
            sub_region = st.selectbox("Region", ["India", "SEA", "Europe"], key="sub_reg")
        with col_t2:
            sub_device = st.selectbox("Device", ["PC", "Android", "iOS", "Console"], key="sub_dev")
            sub_ping = st.number_input("Average Ping (ms)", min_value=0, max_value=2000, value=65)
            sub_duration = st.number_input("Duration (seconds)", min_value=1, max_value=7200, value=300)
        with col_t3:
            sub_score = st.number_input("Score", min_value=0, max_value=1000000, value=2500)
            sub_kills = st.number_input("Kills", min_value=0, max_value=5000, value=12)
            sub_deaths = st.number_input("Deaths", min_value=0, max_value=500, value=4)
            
        submit_btn = st.form_submit_button("Ingest Telemetry Packet")
        
        if submit_btn:
            if not sub_player_id or not sub_match_id:
                st.error("Player ID and Match ID are required.")
            else:
                res, success = client.submit_score(
                    sub_player_id, sub_match_id, sub_region, sub_device,
                    int(sub_ping), int(sub_score), int(sub_kills), int(sub_deaths), int(sub_duration)
                )
                if success:
                    st.markdown("#### Analysis Results:")
                    is_suspicious = res.get("is_suspicious", False)
                    reasons = res.get("suspicion_reasons", "")
                    db_id = res.get("match_record_id")
                    
                    if is_suspicious:
                        st.error(f"⚠️ **Telemetry Flagged (Match ID: {sub_match_id})**\n\n"
                                 f"Suspicious heuristics triggered: {reasons}\n\n"
                                 f"Record ID: #{db_id}")
                    else:
                        st.success(f"✅ **Telemetry Ingested Successfully (Match ID: {sub_match_id})**\n\n"
                                   f"Passed all checks. Recorded in database.\n\n"
                                   f"Record ID: #{db_id}")
                else:
                    st.error("Failed to process ingestion packet.")
