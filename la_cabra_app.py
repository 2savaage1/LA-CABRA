import streamlit as st
import pandas as pd
import requests
from html.parser import HTMLParser

st.set_page_config(
    page_title="LA CABRA 3-Method Model (NBA · CBB · NFL · CFB)",
    page_icon="🐐",
    layout="wide",
)

ESPN_TEAM_URLS = {
    "NBA": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams?limit=50",
    "CBB": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams?groups=50&limit=500",
    "NFL": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams?limit=100",
    "CFB": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams?groups=80&limit=500",
}

ESPN_STANDINGS_URLS = {
    "NBA": "https://site.api.espn.com/apis/v2/sports/basketball/nba/standings",
    "NFL": "https://site.api.espn.com/apis/v2/sports/football/nfl/standings",
}

ESPN_STATS_BASE = {
    "NBA": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams",
    "CBB": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams",
    "NFL": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams",
    "CFB": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams",
}

TEAMRANKINGS_URLS = {
    "NBA_PACE": "https://www.teamrankings.com/nba/stat/possessions-per-game",
    "CBB_PACE": "https://www.teamrankings.com/ncaa-basketball/stat/possessions-per-game",
    "CBB_PPG": "https://www.teamrankings.com/ncaa-basketball/stat/points-per-game",
    "CBB_OPP": "https://www.teamrankings.com/ncaa-basketball/stat/opponent-points-per-game",
}

NBA_TR_ALIASES = {
    "Atlanta Hawks": "Atlanta",
    "Boston Celtics": "Boston",
    "Brooklyn Nets": "Brooklyn",
    "Charlotte Hornets": "Charlotte",
    "Chicago Bulls": "Chicago",
    "Cleveland Cavaliers": "Cleveland",
    "Dallas Mavericks": "Dallas",
    "Denver Nuggets": "Denver",
    "Detroit Pistons": "Detroit",
    "Golden State Warriors": "Golden State",
    "Houston Rockets": "Houston",
    "Indiana Pacers": "Indiana",
    "LA Clippers": "LA Clippers",
    "Los Angeles Clippers": "LA Clippers",
    "Los Angeles Lakers": "LA Lakers",
    "Memphis Grizzlies": "Memphis",
    "Miami Heat": "Miami",
    "Milwaukee Bucks": "Milwaukee",
    "Minnesota Timberwolves": "Minnesota",
    "New Orleans Pelicans": "New Orleans",
    "New York Knicks": "New York",
    "Oklahoma City Thunder": "Okla City",
    "Orlando Magic": "Orlando",
    "Philadelphia 76ers": "Philadelphia",
    "Phoenix Suns": "Phoenix",
    "Portland Trail Blazers": "Portland",
    "Sacramento Kings": "Sacramento",
    "San Antonio Spurs": "San Antonio",
    "Toronto Raptors": "Toronto",
    "Utah Jazz": "Utah",
    "Washington Wizards": "Washington",
}


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_table = False
        self.in_row = False
        self.in_cell = False
        self.rows = []
        self._cur_row = []
        self._cur_cell = []

    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.in_table:
            self.in_table = True
        elif self.in_table and tag == "tr":
            self.in_row = True
            self._cur_row = []
        elif self.in_row and tag in ("td", "th"):
            self.in_cell = True
            self._cur_cell = []

    def handle_endtag(self, tag):
        if self.in_cell and tag in ("td", "th"):
            self.in_cell = False
            self._cur_row.append("".join(self._cur_cell).strip())
        elif self.in_row and tag == "tr":
            self.in_row = False
            if self._cur_row:
                self.rows.append(self._cur_row)
        elif self.in_table and tag == "table":
            self.in_table = False

    def handle_data(self, data):
        if self.in_cell:
            self._cur_cell.append(data)


# ---------------------------------------------------------------------------
# Live Data Loaders (Auto-loaded & Cached)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def fetch_nba_team_stats(season: str = "2026-27"):
    """Try nba_api quickly (4s timeout); if blocked by cloud IP, return None."""
    try:
        from nba_api.stats.endpoints import leaguedashteamstats

        base = leaguedashteamstats.LeagueDashTeamStats(
            season=season,
            per_mode_detailed="PerGame",
            measure_type_detailed_defense="Base",
            timeout=4,
        ).get_data_frames()[0]

        opp = leaguedashteamstats.LeagueDashTeamStats(
            season=season,
            per_mode_detailed="PerGame",
            measure_type_detailed_defense="Opponent",
            timeout=4,
        ).get_data_frames()[0]

        adv = leaguedashteamstats.LeagueDashTeamStats(
            season=season,
            per_mode_detailed="PerGame",
            measure_type_detailed_defense="Advanced",
            timeout=4,
        ).get_data_frames()[0]

        merged = (
            base[["TEAM_ID", "TEAM_NAME", "GP", "PTS"]]
            .merge(opp[["TEAM_ID", "OPP_PTS"]], on="TEAM_ID")
            .merge(adv[["TEAM_ID", "PACE"]], on="TEAM_ID")
            .rename(
                columns={
                    "TEAM_NAME": "Team",
                    "PTS": "PPG",
                    "OPP_PTS": "Opp_PPG",
                    "PACE": "Pace",
                }
            )
        )
        return merged.sort_values("Team").reset_index(drop=True), None
    except Exception as exc:
        return None, str(exc)


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_teamrankings_stat(url: str):
    """Fetch first HTML table from TeamRankings and return {team_name: current_season_float}."""
    try:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; LaCabraModel/1.0)"}
        resp = requests.get(url, headers=headers, timeout=12)
        resp.raise_for_status()
        parser = _TableParser()
        parser.feed(resp.text)
        out = {}
        for row in parser.rows[1:]:
            if len(row) >= 3:
                team = row[1].strip()
                val_str = row[2].strip().replace("%", "")
                try:
                    out[team] = float(val_str)
                except ValueError:
                    continue
        return out, None
    except Exception as exc:
        return {}, str(exc)


def match_teamrankings_value(espn_name: str, tr_dict: dict, default: float, is_nba: bool = False) -> float:
    if not tr_dict:
        return default
    if is_nba and espn_name in NBA_TR_ALIASES:
        alias = NBA_TR_ALIASES[espn_name]
        if alias in tr_dict:
            return tr_dict[alias]
    if espn_name in tr_dict:
        return tr_dict[espn_name]
    low = espn_name.lower()
    best_key = None
    best_len = 0
    for k in tr_dict:
        kl = k.lower()
        if low.startswith(kl) and len(kl) > best_len:
            best_key = k
            best_len = len(kl)
    if best_key:
        return tr_dict[best_key]
    return default


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_espn_standings_ppg(league: str):
    """Fetch current-season PPG and Opp PPG from ESPN v2 standings for NBA or NFL."""
    url = ESPN_STANDINGS_URLS.get(league)
    if not url:
        return {}, "No standings URL"
    try:
        resp = requests.get(url, timeout=12)
        resp.raise_for_status()
        data = resp.json()
        out = {}
        for child in data.get("children", []):
            entries = child.get("standings", {}).get("entries", [])
            for entry in entries:
                team_info = entry.get("team", {})
                name = team_info.get("displayName")
                tid = team_info.get("id")
                stats = {s.get("name"): s.get("value") for s in entry.get("stats", []) if s.get("name") is not None}
                ppg = stats.get("avgPointsFor")
                opp_ppg = stats.get("avgPointsAgainst")
                if ppg is None and stats.get("pointsFor") and stats.get("gamesPlayed"):
                    ppg = float(stats["pointsFor"]) / float(stats["gamesPlayed"])
                if opp_ppg is None and stats.get("pointsAgainst") and stats.get("gamesPlayed"):
                    opp_ppg = float(stats["pointsAgainst"]) / float(stats["gamesPlayed"])
                if name and ppg is not None and opp_ppg is not None:
                    out[name] = {"id": tid, "PPG": float(ppg), "Opp_PPG": float(opp_ppg)}
        return dict(sorted(out.items())), None
    except Exception as exc:
        return {}, str(exc)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_espn_teams(league: str):
    """Fetch team names and IDs from ESPN public API."""
    url = ESPN_TEAM_URLS[league]
    try:
        resp = requests.get(url, timeout=12)
        resp.raise_for_status()
        data = resp.json()
        teams_raw = data["sports"][0]["leagues"][0]["teams"]
        teams = {}
        for item in teams_raw:
            t = item.get("team", {})
            name = t.get("displayName")
            tid = t.get("id")
            if name and tid:
                teams[name] = tid
        return dict(sorted(teams.items())), None
    except Exception as exc:
        return {}, str(exc)


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_espn_team_stats(league: str, team_id: str):
    """Fetch available per-game stats for a specific ESPN team ID."""
    url = f"{ESPN_STATS_BASE[league]}/{team_id}/statistics"
    try:
        resp = requests.get(url, timeout=12)
        resp.raise_for_status()
        data = resp.json()
        stats_map = {}
        categories = data.get("results", {}).get("stats", {}).get("categories", [])
        for cat in categories:
            for stat in cat.get("stats", []):
                name = stat.get("name")
                val = stat.get("value")
                if name is not None and val is not None:
                    stats_map[name] = float(val)
        return stats_map, None
    except Exception as exc:
        return {}, str(exc)


def pick_stat(stats_map: dict, keys: list, default: float):
    for k in keys:
        if k in stats_map:
            return float(stats_map[k]), True
    return default, False


# ---------------------------------------------------------------------------
# Core Math: Basketball (NBA & CBB)
# ---------------------------------------------------------------------------
def run_basketball_model(
    a_ppg: float, a_opp: float, a_pace: float,
    b_ppg: float, b_opp: float, b_pace: float,
):
    a_off_ppp = a_ppg / a_pace
    a_def_ppp = a_opp / a_pace
    b_off_ppp = b_ppg / b_pace
    b_def_ppp = b_opp / b_pace
    shared_pace = (a_pace + b_pace) / 2.0

    m_a_score_a = (a_ppg + b_opp) / 2.0
    m_a_score_b = (b_ppg + a_opp) / 2.0

    m_b_score_a = shared_pace * ((a_off_ppp + b_def_ppp) / 2.0)
    m_b_score_b = shared_pace * ((b_off_ppp + a_def_ppp) / 2.0)

    m_c_score_a = ((a_pace * a_off_ppp) + (a_pace * b_def_ppp)) / 2.0
    m_c_score_b = ((b_pace * b_off_ppp) + (b_pace * a_def_ppp)) / 2.0

    methods = [
        ("Method A (Diagonal Avg)", m_a_score_a, m_a_score_b),
        ("Method B (Shared Pace)", m_b_score_a, m_b_score_b),
        ("Method C (Team Pace)", m_c_score_a, m_c_score_b),
    ]

    cons_a = (m_a_score_a + m_b_score_a + m_c_score_a) / 3.0
    cons_b = (m_a_score_b + m_b_score_b + m_c_score_b) / 3.0

    derived = {
        "a_off_ppp": a_off_ppp,
        "a_def_ppp": a_def_ppp,
        "b_off_ppp": b_off_ppp,
        "b_def_ppp": b_def_ppp,
        "shared_pace": shared_pace,
    }
    return methods, (cons_a, cons_b), derived


# ---------------------------------------------------------------------------
# Core Math: Football (NFL & CFB)
# ---------------------------------------------------------------------------
def run_football_model(
    a_ppg: float, a_opp: float, a_off_plays: float, a_def_plays: float, a_off_ypp: float, a_def_ypp: float,
    b_ppg: float, b_opp: float, b_off_plays: float, b_def_plays: float, b_off_ypp: float, b_def_ypp: float,
):
    exp_snaps_a = (a_off_plays + b_def_plays) / 2.0
    exp_snaps_b = (b_off_plays + a_def_plays) / 2.0
    exp_ypp_a = (a_off_ypp + b_def_ypp) / 2.0
    exp_ypp_b = (b_off_ypp + a_def_ypp) / 2.0

    a_off_ppy = a_ppg / (a_off_plays * a_off_ypp)
    b_off_ppy = b_ppg / (b_off_plays * b_off_ypp)
    a_def_ppy = a_opp / (a_def_plays * a_def_ypp)
    b_def_ppy = b_opp / (b_def_plays * b_def_ypp)

    a_off_ppp = a_ppg / a_off_plays
    b_off_ppp = b_ppg / b_off_plays
    a_def_ppp = a_opp / a_def_plays
    b_def_ppp = b_opp / b_def_plays

    m_a_score_a = (a_ppg + b_opp) / 2.0
    m_a_score_b = (b_ppg + a_opp) / 2.0

    blended_ppy_a = (a_off_ppy + b_def_ppy) / 2.0
    blended_ppy_b = (b_off_ppy + a_def_ppy) / 2.0
    m_b_score_a = exp_snaps_a * exp_ypp_a * blended_ppy_a
    m_b_score_b = exp_snaps_b * exp_ypp_b * blended_ppy_b

    blended_ppp_a = (a_off_ppp + b_def_ppp) / 2.0
    blended_ppp_b = (b_off_ppp + a_def_ppp) / 2.0
    m_c_score_a = exp_snaps_a * blended_ppp_a
    m_c_score_b = exp_snaps_b * blended_ppp_b

    methods = [
        ("Method A (Diagonal Avg)", m_a_score_a, m_a_score_b),
        ("Method B (Volume x Yards)", m_b_score_a, m_b_score_b),
        ("Method C (Snap Efficiency)", m_c_score_a, m_c_score_b),
    ]

    cons_a = (m_a_score_a + m_b_score_a + m_c_score_a) / 3.0
    cons_b = (m_a_score_b + m_b_score_b + m_c_score_b) / 3.0

    derived = {
        "exp_snaps_a": exp_snaps_a,
        "exp_snaps_b": exp_snaps_b,
        "exp_ypp_a": exp_ypp_a,
        "exp_ypp_b": exp_ypp_b,
        "a_off_ppy": a_off_ppy,
        "b_def_ppy": b_def_ppy,
        "a_off_ppp": a_off_ppp,
        "b_def_ppp": b_def_ppp,
    }
    return methods, (cons_a, cons_b), derived


# ---------------------------------------------------------------------------
# Qualification, Unit Sizing & Odds Math
# ---------------------------------------------------------------------------
def calc_breakeven(odds: int) -> float:
    if odds < 0:
        x = abs(odds)
        return x / (x + 100.0)
    return 100.0 / (odds + 100.0)


def calc_risk_win(odds: int, base_u: float) -> str:
    if odds < 0:
        risk = base_u * (abs(odds) / 100.0)
        return f"Risk {risk:.2f}u to win {base_u:.2f}u"
    win = base_u * (odds / 100.0)
    return f"Risk {base_u:.2f}u to win {win:.2f}u"


def evaluate_betting(
    methods, consensus,
    team_a_name: str, team_b_name: str,
    team_a_spread: float, posted_total: float,
    spread_odds: int, total_odds: int,
    injury_cloud: bool,
):
    SPREAD_BAR = 2.80
    TOTAL_BAR = 4.00

    rows = []
    a_spread_passes = 0
    b_spread_passes = 0
    over_passes = 0
    under_passes = 0

    for label, s_a, s_b in methods:
        margin_a = s_a - s_b
        total = s_a + s_b
        cush_a = margin_a + team_a_spread
        cush_b = -margin_a - team_a_spread
        cush_over = total - posted_total
        cush_under = posted_total - total

        if cush_a >= SPREAD_BAR:
            a_spread_passes += 1
        if cush_b >= SPREAD_BAR:
            b_spread_passes += 1
        if cush_over >= TOTAL_BAR:
            over_passes += 1
        if cush_under >= TOTAL_BAR:
            under_passes += 1

        rows.append({
            "Method": label,
            f"{team_a_name}": round(s_a, 2),
            f"{team_b_name}": round(s_b, 2),
            f"Margin ({team_a_name})": round(margin_a, 2),
            "Total": round(total, 2),
            f"{team_a_name} Spread Cush": round(cush_a, 2),
            f"{team_b_name} Spread Cush": round(cush_b, 2),
            "Over Cush": round(cush_over, 2),
            "Under Cush": round(cush_under, 2),
        })

    cons_a, cons_b = consensus
    cons_margin = cons_a - cons_b
    cons_total = cons_a + cons_b
    cons_cush_a = cons_margin + team_a_spread
    cons_cush_b = -cons_margin - team_a_spread
    cons_cush_over = cons_total - posted_total
    cons_cush_under = posted_total - cons_total

    rows.append({
        "Method": "3-Method Consensus",
        f"{team_a_name}": round(cons_a, 2),
        f"{team_b_name}": round(cons_b, 2),
        f"Margin ({team_a_name})": round(cons_margin, 2),
        "Total": round(cons_total, 2),
        f"{team_a_name} Spread Cush": round(cons_cush_a, 2),
        f"{team_b_name} Spread Cush": round(cons_cush_b, 2),
        "Over Cush": round(cons_cush_over, 2),
        "Under Cush": round(cons_cush_under, 2),
    })

    spread_play = "FAIL / NO PLAY"
    spread_tier = "0.00u"
    if a_spread_passes == 3 and cons_cush_a >= SPREAD_BAR:
        spread_play = f"PASS 3/3 — {team_a_name} {team_a_spread:+.1f} (+{cons_cush_a:.2f} pts)"
        spread_tier = "2.00u (Max Edge)" if (cons_cush_a >= 4.50 and not injury_cloud) else (
            "1.00u (Standard)" + (" [Injury Cloud]" if injury_cloud else "")
        )
    elif b_spread_passes == 3 and cons_cush_b >= SPREAD_BAR:
        spread_play = f"PASS 3/3 — {team_b_name} {-team_a_spread:+.1f} (+{cons_cush_b:.2f} pts)"
        spread_tier = "2.00u (Max Edge)" if (cons_cush_b >= 4.50 and not injury_cloud) else (
            "1.00u (Standard)" + (" [Injury Cloud]" if injury_cloud else "")
        )

    total_play = "FAIL / NO PLAY"
    total_tier = "0.00u"
    if over_passes == 3 and cons_cush_over >= TOTAL_BAR:
        total_play = f"PASS 3/3 — OVER {posted_total:.1f} (+{cons_cush_over:.2f} pts)"
        total_tier = "2.00u (Max Edge)" if (cons_cush_over >= 6.00 and not injury_cloud) else (
            "1.00u (Standard)" + (" [Injury Cloud]" if injury_cloud else "")
        )
    elif under_passes == 3 and cons_cush_under >= TOTAL_BAR:
        total_play = f"PASS 3/3 — UNDER {posted_total:.1f} (+{cons_cush_under:.2f} pts)"
        total_tier = "2.00u (Max Edge)" if (cons_cush_under >= 6.00 and not injury_cloud) else (
            "1.00u (Standard)" + (" [Injury Cloud]" if injury_cloud else "")
        )

    return pd.DataFrame(rows), {
        "spread_play": spread_play,
        "spread_tier": spread_tier,
        "spread_risk_win": calc_risk_win(spread_odds, 2.0 if "2.00u" in spread_tier else 1.0),
        "spread_be": calc_breakeven(spread_odds),
        "total_play": total_play,
        "total_tier": total_tier,
        "total_risk_win": calc_risk_win(total_odds, 2.0 if "2.00u" in total_tier else 1.0),
        "total_be": calc_breakeven(total_odds),
    }


# ---------------------------------------------------------------------------
# UI Layout
# ---------------------------------------------------------------------------
st.title("LA CABRA 3-Method Efficiency & Projection Model")
st.caption("Lightweight projection engine for NBA, CBB, NFL, and CFB.")

league = st.radio("Select League", ["NBA", "CBB", "NFL", "CFB"], horizontal=True)

# ---------------- BASKETBALL: NBA & CBB ----------------
if league in ("NBA", "CBB"):
    df_live = None
    espn_standings = {}
    espn_teams = {}
    tr_pace = {}
    tr_cbb_ppg = {}
    tr_cbb_opp = {}

    if league == "NBA":
        with st.sidebar:
            st.header("NBA Settings")
            season_str = st.text_input("NBA Season", value="2026-27")
            if st.button("Refresh NBA Stats", use_container_width=True):
                fetch_nba_team_stats.clear()
                fetch_espn_standings_ppg.clear()
                fetch_teamrankings_stat.clear()
        df_live, _ = fetch_nba_team_stats(season_str)
        if df_live is None:
            espn_standings, st_err = fetch_espn_standings_ppg("NBA")
            tr_pace, _ = fetch_teamrankings_stat(TEAMRANKINGS_URLS["NBA_PACE"])
            if espn_standings and tr_pace:
                st.success("Live NBA stats loaded: **PPG & Opp PPG** (ESPN Standings) + **Pace** (TeamRankings).")
            elif espn_standings:
                st.info("Live **PPG & Opp PPG** loaded (ESPN Standings). TeamRankings Pace unavailable — verify Pace below.")
            else:
                st.warning(f"Could not load NBA stats ({st_err}). Enter stats manually below.")
    else:
        espn_teams, err = fetch_espn_teams("CBB")
        tr_pace, _ = fetch_teamrankings_stat(TEAMRANKINGS_URLS["CBB_PACE"])
        tr_cbb_ppg, _ = fetch_teamrankings_stat(TEAMRANKINGS_URLS["CBB_PPG"])
        tr_cbb_opp, _ = fetch_teamrankings_stat(TEAMRANKINGS_URLS["CBB_OPP"])
        if tr_pace and tr_cbb_ppg and tr_cbb_opp:
            st.success("Live CBB stats loaded from **TeamRankings** (D-I PPG, Opp PPG, and Pace).")
        elif err:
            st.warning(f"Could not load CBB team list ({err}). You can enter teams manually below.")

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Team A")
        if league == "NBA" and df_live is not None:
            team_a_name = st.selectbox("Select Team A", df_live["Team"].tolist(), index=0, key="nba_a")
            row_a = df_live[df_live["Team"] == team_a_name].iloc[0]
            def_a_ppg, def_a_opp, def_a_pace = float(row_a["PPG"]), float(row_a["Opp_PPG"]), float(row_a["Pace"])
        elif league == "NBA" and espn_standings:
            team_a_name = st.selectbox("Select Team A", list(espn_standings.keys()), index=0, key="nba_espn_a")
            def_a_ppg = espn_standings[team_a_name]["PPG"]
            def_a_opp = espn_standings[team_a_name]["Opp_PPG"]
            def_a_pace = match_teamrankings_value(team_a_name, tr_pace, 99.5, is_nba=True)
        elif league == "CBB" and espn_teams:
            team_a_name = st.selectbox("Select Team A", list(espn_teams.keys()), index=0, key="cbb_a")
            def_a_ppg = match_teamrankings_value(team_a_name, tr_cbb_ppg, 76.0)
            def_a_opp = match_teamrankings_value(team_a_name, tr_cbb_opp, 70.5)
            def_a_pace = match_teamrankings_value(team_a_name, tr_pace, 68.5)
        else:
            team_a_name = st.text_input("Team A Name", value="Team A")
            def_a_ppg, def_a_opp, def_a_pace = (115.0, 112.0, 99.5) if league == "NBA" else (76.0, 70.5, 68.5)

        a_ppg = st.number_input("Team A PPG", value=float(def_a_ppg), step=0.1, format="%.2f", key=f"{league}_a_ppg_{team_a_name}")
        a_opp = st.number_input("Team A Opp PPG", value=float(def_a_opp), step=0.1, format="%.2f", key=f"{league}_a_opp_{team_a_name}")
        a_pace = st.number_input("Team A Pace", value=float(def_a_pace), step=0.1, format="%.2f", key=f"{league}_a_pace_{team_a_name}")
        a_star_out = st.number_input("Team A Star/Starter Out Adj (PPG)", value=0.0, step=0.5, format="%.1f")

    with col2:
        st.subheader("Team B")
        if league == "NBA" and df_live is not None:
            team_b_name = st.selectbox("Select Team B", df_live["Team"].tolist(), index=1, key="nba_b")
            row_b = df_live[df_live["Team"] == team_b_name].iloc[0]
            def_b_ppg, def_b_opp, def_b_pace = float(row_b["PPG"]), float(row_b["Opp_PPG"]), float(row_b["Pace"])
        elif league == "NBA" and espn_standings:
            team_b_name = st.selectbox("Select Team B", list(espn_standings.keys()), index=1, key="nba_espn_b")
            def_b_ppg = espn_standings[team_b_name]["PPG"]
            def_b_opp = espn_standings[team_b_name]["Opp_PPG"]
            def_b_pace = match_teamrankings_value(team_b_name, tr_pace, 98.5, is_nba=True)
        elif league == "CBB" and espn_teams:
            team_b_name = st.selectbox("Select Team B", list(espn_teams.keys()), index=1, key="cbb_b")
            def_b_ppg = match_teamrankings_value(team_b_name, tr_cbb_ppg, 73.5)
            def_b_opp = match_teamrankings_value(team_b_name, tr_cbb_opp, 72.0)
            def_b_pace = match_teamrankings_value(team_b_name, tr_pace, 67.8)
        else:
            team_b_name = st.text_input("Team B Name", value="Team B")
            def_b_ppg, def_b_opp, def_b_pace = (112.5, 114.0, 98.2) if league == "NBA" else (73.5, 72.0, 67.8)

        b_ppg = st.number_input("Team B PPG", value=float(def_b_ppg), step=0.1, format="%.2f", key=f"{league}_b_ppg_{team_b_name}")
        b_opp = st.number_input("Team B Opp PPG", value=float(def_b_opp), step=0.1, format="%.2f", key=f"{league}_b_opp_{team_b_name}")
        b_pace = st.number_input("Team B Pace", value=float(def_b_pace), step=0.1, format="%.2f", key=f"{league}_b_pace_{team_b_name}")
        b_star_out = st.number_input("Team B Star/Starter Out Adj (PPG)", value=0.0, step=0.5, format="%.1f")

    st.subheader("Market Lines & Context")
    m1, m2, m3, m4 = st.columns(4)
    team_a_spread = m1.number_input(f"{team_a_name} Spread", value=-3.5, step=0.5)
    posted_total = m2.number_input("Posted Total", value=226.5 if league == "NBA" else 145.5, step=0.5)
    spread_odds = m3.number_input("Spread Odds", value=-110, step=1)
    total_odds = m4.number_input("Total Odds", value=-110, step=1)

    c1, c2, c3 = st.columns(3)
    injury_cloud = c1.checkbox("GTD / Multiple Core Starters Questionable")
    b2b_note = c2.text_input("Rest / B2B Notes", placeholder="e.g., Team A on road B2B")
    cbb_filtered = c3.checkbox("CBB Non-D-I Blowouts Stripped", value=(league == "CBB")) if league == "CBB" else False

    methods, consensus, derived = run_basketball_model(
        a_ppg + a_star_out, a_opp, a_pace,
        b_ppg + b_star_out, b_opp, b_pace,
    )

    df_res, verdict = evaluate_betting(
        methods, consensus,
        team_a_name, team_b_name,
        team_a_spread, posted_total,
        int(spread_odds), int(total_odds),
        injury_cloud,
    )

# ---------------- FOOTBALL: NFL & CFB ----------------
else:
    espn_standings, _ = fetch_espn_standings_ppg(league) if league == "NFL" else ({}, None)
    espn_teams, err = fetch_espn_teams(league)
    if err and not espn_standings:
        st.warning(f"Could not load {league} team list ({err}). You can enter teams manually below.")

    team_list = list(espn_standings.keys()) if (league == "NFL" and espn_standings) else list(espn_teams.keys())

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Team A")
        if team_list:
            team_a_name = st.selectbox("Select Team A", team_list, index=0, key=f"{league}_a")
            tid_a = espn_standings[team_a_name]["id"] if (league == "NFL" and espn_standings) else espn_teams.get(team_a_name)
            stats_a, _ = fetch_espn_team_stats(league, tid_a) if tid_a else ({}, None)
            def_a_ppg = espn_standings[team_a_name]["PPG"] if (league == "NFL" and espn_standings) else pick_stat(stats_a, ["totalPointsPerGame", "avgPoints"], 31.5)[0]
            def_a_opp = espn_standings[team_a_name]["Opp_PPG"] if (league == "NFL" and espn_standings) else 22.0
            def_a_ypp, _ = pick_stat(stats_a, ["yardsPerPlay"], 5.6 if league == "NFL" else 6.1)
        else:
            team_a_name = st.text_input("Team A Name", value="Team A")
            def_a_ppg = 25.5 if league == "NFL" else 31.5
            def_a_opp = 20.5
            def_a_ypp = 5.6 if league == "NFL" else 6.1

        a_ppg = st.number_input("Team A PPG", value=float(def_a_ppg), step=0.1, key=f"{league}_a_ppg_{team_a_name}")
        a_opp = st.number_input("Team A Opp PPG", value=float(def_a_opp), step=0.1, key=f"{league}_a_opp_{team_a_name}")
        a_off_plays = st.number_input("Team A Off Plays/G", value=64.0 if league == "NFL" else 70.0, step=0.5, key=f"{league}_a_op_{team_a_name}")
        a_def_plays = st.number_input("Team A Def Plays/G", value=62.5 if league == "NFL" else 68.0, step=0.5, key=f"{league}_a_dp_{team_a_name}")
        a_off_ypp = st.number_input("Team A Off YPP", value=float(def_a_ypp), step=0.05, key=f"{league}_a_oy_{team_a_name}")
        a_def_ypp = st.number_input("Team A Def YPP Allowed", value=5.2, step=0.05, key=f"{league}_a_dy_{team_a_name}")
        a_qb_adj = st.number_input("Team A QB/Key Out Adj (PPG)", value=0.0, step=0.5)

    with col2:
        st.subheader("Team B")
        if team_list:
            team_b_name = st.selectbox("Select Team B", team_list, index=1, key=f"{league}_b")
            tid_b = espn_standings[team_b_name]["id"] if (league == "NFL" and espn_standings) else espn_teams.get(team_b_name)
            stats_b, _ = fetch_espn_team_stats(league, tid_b) if tid_b else ({}, None)
            def_b_ppg = espn_standings[team_b_name]["PPG"] if (league == "NFL" and espn_standings) else pick_stat(stats_b, ["totalPointsPerGame", "avgPoints"], 27.0)[0]
            def_b_opp = espn_standings[team_b_name]["Opp_PPG"] if (league == "NFL" and espn_standings) else 24.0
            def_b_ypp, _ = pick_stat(stats_b, ["yardsPerPlay"], 5.3 if league == "NFL" else 5.5)
        else:
            team_b_name = st.text_input("Team B Name", value="Team B")
            def_b_ppg = 22.5 if league == "NFL" else 27.0
            def_b_opp = 22.0
            def_b_ypp = 5.3 if league == "NFL" else 5.5

        b_ppg = st.number_input("Team B PPG", value=float(def_b_ppg), step=0.1, key=f"{league}_b_ppg_{team_b_name}")
        b_opp = st.number_input("Team B Opp PPG", value=float(def_b_opp), step=0.1, key=f"{league}_b_opp_{team_b_name}")
        b_off_plays = st.number_input("Team B Off Plays/G", value=63.0 if league == "NFL" else 69.0, step=0.5, key=f"{league}_b_op_{team_b_name}")
        b_def_plays = st.number_input("Team B Def Plays/G", value=64.0 if league == "NFL" else 69.5, step=0.5, key=f"{league}_b_dp_{team_b_name}")
        b_off_ypp = st.number_input("Team B Off YPP", value=float(def_b_ypp), step=0.05, key=f"{league}_b_oy_{team_b_name}")
        b_def_ypp = st.number_input("Team B Def YPP Allowed", value=5.4, step=0.05, key=f"{league}_b_dy_{team_b_name}")
        b_qb_adj = st.number_input("Team B QB/Key Out Adj (PPG)", value=0.0, step=0.5)

    st.subheader("Market Lines & Context")
    m1, m2, m3, m4 = st.columns(4)
    team_a_spread = m1.number_input(f"{team_a_name} Spread", value=-3.0, step=0.5)
    posted_total = m2.number_input("Posted Total", value=46.5 if league == "NFL" else 54.5, step=0.5)
    spread_odds = m3.number_input("Spread Odds", value=-110, step=1)
    total_odds = m4.number_input("Total Odds", value=-110, step=1)
    injury_cloud = st.checkbox("QB / Multiple Core Starters Questionable (Injury Cloud)")
    b2b_note = st.text_input("Weather / Rest / Spot Notes", placeholder="e.g., 20 mph wind, short week")

    methods, consensus, derived = run_football_model(
        a_ppg + a_qb_adj, a_opp, a_off_plays, a_def_plays, a_off_ypp, a_def_ypp,
        b_ppg + b_qb_adj, b_opp, b_off_plays, b_def_plays, b_off_ypp, b_def_ypp,
    )

    df_res, verdict = evaluate_betting(
        methods, consensus,
        team_a_name, team_b_name,
        team_a_spread, posted_total,
        int(spread_odds), int(total_odds),
        injury_cloud,
    )

# ---------------------------------------------------------------------------
# Shared Output Section (All 4 Leagues)
# ---------------------------------------------------------------------------
st.divider()
st.subheader(f"{league} Projections & 3/3 Qualification")
st.dataframe(df_res, use_container_width=True, hide_index=True)

v1, v2 = st.columns(2)
with v1:
    st.markdown(f"**Spread Verdict:** `{verdict['spread_play']}`")
    if "PASS" in verdict["spread_play"]:
        st.write(f"Sizing: **{verdict['spread_tier']}** | {verdict['spread_risk_win']} | Break-even: **{verdict['spread_be']*100:.2f}%**")
with v2:
    st.markdown(f"**Total Verdict:** `{verdict['total_play']}`")
    if "PASS" in verdict["total_play"]:
        st.write(f"Sizing: **{verdict['total_tier']}** | {verdict['total_risk_win']} | Break-even: **{verdict['total_be']*100:.2f}%**")

with st.expander("Derived Efficiency Metrics & Context Caveats"):
    if league in ("NBA", "CBB"):
        st.write(
            f"**Shared Pace:** {derived['shared_pace']:.2f} | "
            f"**{team_a_name} Off/Def PPP:** {derived['a_off_ppp']:.4f} / {derived['a_def_ppp']:.4f} | "
            f"**{team_b_name} Off/Def PPP:** {derived['b_off_ppp']:.4f} / {derived['b_def_ppp']:.4f}"
        )
    else:
        st.write(
            f"**Expected Snaps:** {team_a_name} {derived['exp_snaps_a']:.1f} / {team_b_name} {derived['exp_snaps_b']:.1f} | "
            f"**Expected YPP:** {team_a_name} {derived['exp_ypp_a']:.2f} / {team_b_name} {derived['exp_ypp_b']:.2f}"
        )
    if b2b_note:
        st.write(f"Schedule / Spot Note: {b2b_note}")
