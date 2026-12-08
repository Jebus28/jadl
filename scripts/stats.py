#!/usr/bin/env python3
"""
All-time league statistics, computed from every season Sleeper holds.

The league has two eras:
  * BCE — Before the Conference Era. Seasons one and two, 2020 and 2021.
    Everyone played everyone; there were no conferences.
  * The Conference Era — season three onward, 2022 to date, when the
    Lombardi (LFC) and Madden (MFC) conferences came in.

Head-to-head records are kept three ways because of that: against your own
conference, against the other one, and everything from BCE.
"""
from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone

SLOT_ELIGIBILITY = {
    "QB": {"QB"}, "RB": {"RB"}, "WR": {"WR"}, "TE": {"TE"}, "K": {"K"}, "DEF": {"DEF"},
    "FLEX": {"RB", "WR", "TE"},
    "WRRB_FLEX": {"RB", "WR"},
    "REC_FLEX": {"WR", "TE"},
    "SUPER_FLEX": {"QB", "RB", "WR", "TE"},
}
SINGLE_SLOTS = {"QB", "RB", "WR", "TE", "K", "DEF"}


def optimal_points(scores: dict | None, roster_positions: list, players: dict,
                   played_as: dict | None = None) -> float:
    """
    The most a lineup could have scored - Sleeper's max points - from every
    rostered player's score that week. A player fills his position, or any
    position he was started at that season: Sleeper re-files players now and
    then, and Travis Hunter is a DB in its index now but played WR in 2025.
    """
    pool = []
    for pid, score in (scores or {}).items():
        eligible = set((played_as or {}).get(pid, ()))
        if (players.get(pid) or {}).get("position"):
            eligible.add(players[pid]["position"])
        if eligible:
            pool.append((pid, eligible, float(score or 0)))
    pool.sort(key=lambda row: row[2], reverse=True)
    slots = sorted((s for s in roster_positions if s in SLOT_ELIGIBILITY),
                   key=lambda s: len(SLOT_ELIGIBILITY[s]))
    used, total = set(), 0.0
    for slot in slots:
        for pid, eligible, score in pool:
            if pid not in used and eligible & SLOT_ELIGIBILITY[slot]:
                used.add(pid)
                total += score
                break
    return round(total, 2)


def _pts(settings: dict, key: str) -> float:
    return round((settings.get(key) or 0) + (settings.get(f"{key}_decimal") or 0) / 100, 2)


def bracket_pairs(bracket: list | None) -> set:
    """The set of roster pairings that met in a bracket."""
    pairs = set()
    for match in bracket or []:
        t1, t2 = match.get("t1"), match.get("t2")
        if isinstance(t1, int) and isinstance(t2, int):
            pairs.add(frozenset((t1, t2)))
    return pairs


def final_places(brackets: dict, roster_owner: dict, playoff_teams: int) -> dict:
    """
    owner_id -> final place, from the placement games. The winners bracket settles
    1st to 6th. The losers bracket - the toilet bowl - settles the rest, winners
    advancing, so its p=1 game is for 7th (and the 1.01) and the loser of its last
    game is 10th, Loser of All Losers. Empty until every placement game is played.
    """
    out = {}
    for name, offset in (("winners_bracket", 0), ("losers_bracket", playoff_teams)):
        for match in brackets.get(name) or []:
            p, w, l = match.get("p"), match.get("w"), match.get("l")
            if p and w and l and roster_owner.get(w) and roster_owner.get(l):
                out[roster_owner[w]] = offset + p
                out[roster_owner[l]] = offset + p + 1
    return out if len(out) == len(roster_owner) else {}


def index_season(season: dict, conference_from: int, through_week: int | None = None) -> dict:
    """
    Flatten one season into something the all-time maths can walk. `through_week`
    is the last week whose games are over; later weeks are left out, so a week
    still being played never counts as a result or sets a record.
    """
    year = int(season.get("season") or 0)
    rosters = season.get("rosters") or []
    settings = season.get("settings") or {}
    brackets = season.get("brackets") or {}

    roster_owner = {r["roster_id"]: r.get("owner_id") for r in rosters}
    roster_div = {r["roster_id"]: str((r.get("settings") or {}).get("division") or "1") for r in rosters}
    positions = season.get("roster_positions") or []

    fixtures, lineups, squads, played_as = {}, {}, {}, defaultdict(set)
    for wk, entries in (season.get("matchups") or {}).items():
        if through_week is not None and int(wk) > through_week:
            continue
        grouped = defaultdict(list)
        for entry in entries:
            if entry.get("matchup_id") is not None:
                grouped[entry["matchup_id"]].append(entry)
                # Who started and what each scored, for the player records.
                lineups.setdefault(int(wk), {})[entry["roster_id"]] = [
                    (pid, round(float(pts or 0), 2))
                    for pid, pts in zip(entry.get("starters") or [], entry.get("starters_points") or [])
                    if pid and pid != "0"
                ]
                # Every rostered player's score, for max points and Best Manager.
                squads.setdefault(int(wk), {})[entry["roster_id"]] = entry.get("players_points") or {}
                for slot, pid in zip(positions, entry.get("starters") or []):
                    if slot in SINGLE_SLOTS and pid and pid != "0":
                        played_as[pid].add(slot)
        rows = []
        for sides in grouped.values():
            if len(sides) == 2:
                a, b = sides
                rows.append((
                    (a["roster_id"], round(float(a.get("points") or 0), 2)),
                    (b["roster_id"], round(float(b.get("points") or 0), 2)),
                ))
        fixtures[int(wk)] = rows

    playoff_teams = settings.get("playoff_teams") or 6
    playoff_week_start = settings.get("playoff_week_start") or 15
    starters = [p for p in season.get("roster_positions") or [] if p not in ("BN", "IR", "TAXI")]
    return {
        "season": year,
        "era": "conference" if year >= conference_from else "bce",
        "playoff_week_start": playoff_week_start,
        "playoff_teams": playoff_teams,
        # The last regular-season week has been played, so the table is final.
        "regular_done": any(a[1] or b[1] for a, b in fixtures.get(playoff_week_start - 1, [])),
        "flex": starters.count("FLEX"),
        # Starting slots a player fills. DEF is a team, so it is not one.
        "players": len([p for p in starters if p != "DEF"]),
        "final": final_places(brackets, roster_owner, playoff_teams),
        "roster_owner": roster_owner,
        "roster_div": roster_div,
        "fixtures": fixtures,
        "lineups": lineups,
        "squads": squads,
        "played_as": dict(played_as),
        "roster_positions": positions,
        # The final: the winners bracket's game for 1st, as (winner, loser) roster ids.
        "title_game": next(((m["w"], m["l"]) for m in brackets.get("winners_bracket") or []
                            if m.get("p") == 1 and m.get("w") and m.get("l")), None),
        "winners": bracket_pairs(brackets.get("winners_bracket")),
        "losers": bracket_pairs(brackets.get("losers_bracket")),
        "rosters": rosters,
    }


def games(season: dict):
    """
    Every game that counts in an indexed season, in week order, as
    (week, phase, (roster_id, points), (roster_id, points)), phase being
    "regular", "playoffs" or "consolation". Unplayed weeks are skipped, and so
    are playoff-week games in neither bracket: Sleeper still pairs eliminated
    teams off against each other, and counting those would inflate records.
    """
    cutoff = season["playoff_week_start"]
    for wk, rows in sorted(season["fixtures"].items()):
        for a, b in rows:
            if a[1] == 0 and b[1] == 0:
                continue
            pairing = frozenset((a[0], b[0]))
            if wk < cutoff:
                phase = "regular"
            elif pairing in season["winners"]:
                phase = "playoffs"
            elif pairing in season["losers"]:
                phase = "consolation"
            else:
                continue
            yield wk, phase, a, b


def blank_record() -> dict:
    return {"w": 0, "l": 0, "t": 0}


def _log(rec: dict, mine: float, theirs: float) -> None:
    if mine > theirs:
        rec["w"] += 1
    elif mine < theirs:
        rec["l"] += 1
    else:
        rec["t"] += 1


def all_time(seasons: list[dict], transactions: dict | None = None) -> dict:
    """
    owner_id -> career totals, per-era head-to-head, and notable single weeks.
    `seasons` should be indexed seasons, any order.
    """
    stats = defaultdict(lambda: {
        "career": blank_record(),
        "bce": blank_record(),
        "vs_lfc": blank_record(),
        "vs_mfc": blank_record(),
        "playoffs": blank_record(),
        "consolation": blank_record(),
        "playoff_seasons": set(),
        "pf": 0.0,
        "pa": 0.0,
        "games": 0,
        "best_week": None,     # (points, season, week)
        "worst_week": None,
        "h2h": defaultdict(lambda: {
            "bce": blank_record(),
            "conference": blank_record(),
            "playoffs": blank_record(),
            "consolation": blank_record(),
            "opponent_division": None,
        }),
        "seasons_played": set(),
        "trades": 0,
    })

    for season in sorted(seasons, key=lambda s: s["season"]):
        owner = season["roster_owner"]
        div = season["roster_div"]
        era = season["era"]

        for wk, phase, (rid_a, pts_a), (rid_b, pts_b) in games(season):
            ua, ub = owner.get(rid_a), owner.get(rid_b)
            if not ua or not ub:
                continue

            for me, opp, mine, theirs, opp_rid in (
                (ua, ub, pts_a, pts_b, rid_b),
                (ub, ua, pts_b, pts_a, rid_a),
            ):
                s = stats[me]
                s["seasons_played"].add(season["season"])
                h2h = s["h2h"][opp]

                # Best and worst weeks span every game, playoffs included - Dave's
                # 204.86 came in a playoff week. A side yet to score has not played.
                if mine:
                    best = s["best_week"]
                    if best is None or mine > best[0]:
                        s["best_week"] = (mine, season["season"], wk)
                    worst = s["worst_week"]
                    if worst is None or mine < worst[0]:
                        s["worst_week"] = (mine, season["season"], wk)

                if phase == "regular":
                    _log(s["career"], mine, theirs)
                    s["pf"] += mine
                    s["pa"] += theirs
                    s["games"] += 1

                    if era == "bce":
                        _log(s["bce"], mine, theirs)
                        _log(h2h["bce"], mine, theirs)
                    else:
                        bucket = "vs_lfc" if div.get(opp_rid) == "1" else "vs_mfc"
                        _log(s[bucket], mine, theirs)
                        _log(h2h["conference"], mine, theirs)
                        h2h["opponent_division"] = div.get(opp_rid)
                else:
                    _log(s[phase], mine, theirs)
                    _log(h2h[phase], mine, theirs)
                    if phase == "playoffs":
                        s["playoff_seasons"].add(season["season"])

    for owner_id, s in stats.items():
        played = s["career"]["w"] + s["career"]["l"] + s["career"]["t"]
        s["win_pct"] = round(100 * (s["career"]["w"] + 0.5 * s["career"]["t"]) / played) if played else 0
        s["ppg"] = round(s["pf"] / s["games"], 1) if s["games"] else 0.0
        s["pf"] = round(s["pf"], 2)
        s["pa"] = round(s["pa"], 2)
        s["playoff_appearances"] = len(s["playoff_seasons"])

    if transactions:
        for owner_id, count in transactions.items():
            if owner_id in stats:
                stats[owner_id]["trades"] = count

    return stats


def _owners(season: dict) -> dict:
    return {r["roster_id"]: r.get("owner_id") for r in season.get("rosters") or []}


# --------------------------------------------------------------------------- #
# trades - the Trade Centre
# --------------------------------------------------------------------------- #
# A trade is held as a list of moves, each one asset going from one manager to
# another: a player, a draft pick (season, round and whose pick it was to begin
# with) or FAAB. Sleeper's trades and the ones made by hand take the same shape.
def kickoff(year: int, state: dict | None = None) -> date:
    """
    The day an NFL season starts. Sleeper gives it for the season it is on;
    otherwise it is the Thursday after Labor Day, the first Monday in September.
    """
    if state and str(state.get("season")) == str(year) and state.get("season_start_date"):
        return date.fromisoformat(state["season_start_date"])
    first = date(year, 9, 1)
    return first + timedelta(days=(7 - first.weekday()) % 7 + 3)


def trade_window(trade: dict, state: dict | None = None) -> tuple:
    """
    ("in", 2025) for a trade made during the 2025 season; ("off", 2025) for one
    in the off-season before it, the old site's "2024/25 off-season". Sleeper
    files everything from a league's creation to the end of week one under leg
    1, so a leg-1 trade is in-season only once kickoff day is over.
    """
    season, leg = trade["season"], trade.get("leg")
    if leg and leg > trade.get("last_week", 17):
        return ("off", season + 1)
    if leg and leg > 1:
        return ("in", season)
    over = datetime.combine(kickoff(season, state) + timedelta(days=1), time(), timezone.utc)
    return ("off", season) if trade["when"] < over.timestamp() * 1000 else ("in", season)


def _sleeper_trade(txn: dict, owner: dict) -> dict:
    rosters = txn.get("roster_ids") or []
    drops = txn.get("drops") or {}
    moves = []
    for pid, rid in (txn.get("adds") or {}).items():
        giver = drops.get(pid)
        if giver is None and len(rosters) == 2:
            giver = next(r for r in rosters if r != rid)
        moves.append({"kind": "player", "player_id": pid, "to": owner.get(rid), "from": owner.get(giver)})
    for pick in txn.get("draft_picks") or []:
        moves.append({"kind": "pick", "season": str(pick["season"]), "round": pick["round"],
                      "original": owner.get(pick["roster_id"]),
                      "to": owner.get(pick["owner_id"]), "from": owner.get(pick["previous_owner_id"])})
    for faab in txn.get("waiver_budget") or []:
        moves.append({"kind": "faab", "amount": faab["amount"],
                      "to": owner.get(faab["receiver"]), "from": owner.get(faab["sender"])})
    return {"id": txn["transaction_id"], "when": txn.get("status_updated") or txn.get("created") or 0,
            "leg": txn.get("leg"), "manual": False, "note": "",
            "owners": [owner.get(r) for r in rosters], "moves": moves}


def manual_trades(entries: list[dict], managers: dict, players: dict) -> list[dict]:
    """
    The trades Sleeper never recorded, from league.config.json: deals done by
    hand on draft day, the picks moved in the draft room and any player by a
    commissioner move. `managers` maps name -> user_id. A pick is written
    "season round original-owner" - "2025 3 Dave" is Dave's 2025 third - and a
    player by name, or by Sleeper id where the name is not unique.
    """
    lookup = defaultdict(list)
    for pid, p in players.items():
        if p.get("full_name"):
            lookup[p["full_name"].lower()].append(pid)

    def uid(name):
        if name not in managers:
            raise SystemExit(f"manual_trades: there is no manager called {name!r}")
        return managers[name]

    def player_id(name):
        if str(name).isdigit():
            return str(name)
        found = lookup.get(str(name).lower(), [])
        if len(found) != 1:
            raise SystemExit(f"manual_trades: {name!r} matches {len(found)} players - give the Sleeper id")
        return found[0]

    out = []
    for i, entry in enumerate(entries):
        # A day, or a day and a UTC time where it has to sort against other trades.
        stamp = datetime.fromisoformat(str(entry["date"]))
        if len(str(entry["date"])) == 10:
            stamp = stamp.replace(hour=12)
        stamp = stamp.replace(tzinfo=stamp.tzinfo or timezone.utc)
        day = stamp.date()
        sides = list((entry.get("sides") or {}).items())
        if len(sides) != 2:
            raise SystemExit(f"manual_trades: the {day} trade needs exactly two sides")
        (a, got_a), (b, got_b) = sides
        moves = []
        for to, frm, got in ((uid(a), uid(b), got_a), (uid(b), uid(a), got_b)):
            for name in got.get("players") or []:
                moves.append({"kind": "player", "player_id": player_id(name), "to": to, "from": frm})
            for text in got.get("picks") or []:
                season, rnd, original = str(text).split()
                moves.append({"kind": "pick", "season": season, "round": int(rnd),
                              "original": uid(original), "to": to, "from": frm})
            if got.get("faab"):
                moves.append({"kind": "faab", "amount": int(got["faab"]), "to": to, "from": frm})
        # Trades at the same moment keep the order they are listed in.
        out.append({"id": f"manual-{day}-{i}", "when": int(stamp.timestamp() * 1000) + i,
                    "season": day.year, "leg": None, "manual": True, "note": entry.get("note") or "",
                    "owners": [uid(a), uid(b)], "moves": moves})
    return out


def trade_log(seasons: list[dict], manual: list[dict] = (), state: dict | None = None) -> list[dict]:
    """
    Every completed trade, oldest first: Sleeper's, and the ones it never
    recorded. Each carries its window - the season it was made in, or the
    off-season before one - and its number within that window, oldest first,
    as the old Trade Centre numbered them.
    """
    log = [dict(t) for t in manual]
    for season in seasons:
        owner = _owners(season)
        last_week = ((season.get("settings") or {}).get("playoff_week_start") or 15) + 2
        for items in (season.get("transactions") or {}).values():
            for txn in items:
                if txn.get("type") == "trade" and txn.get("status") == "complete":
                    log.append(dict(_sleeper_trade(txn, owner), season=int(season["season"]),
                                    last_week=last_week))
    log.sort(key=lambda t: t["when"])
    count = defaultdict(int)
    for trade in log:
        trade["window"] = trade_window(trade, state)
        count[trade["window"]] += 1
        trade["number"] = count[trade["window"]]
    return log


def draft_board(seasons: list[dict]) -> dict:
    """
    (season, round, original owner) -> what became of that pick: its number in
    the round and the player taken with it. Read from the rookie drafts, whose
    slot map says whose pick each slot was to begin with. The first season's
    draft was the startup, not a rookie draft, so it is left out.
    """
    board = {}
    for season in seasons:
        if season.get("previous_league_id") in (None, "", "0"):
            continue
        owner = _owners(season)
        for draft in season.get("drafts") or []:
            slots = {int(k): owner.get(v) for k, v in (draft.get("slot_to_roster_id") or {}).items()}
            teams = draft.get("teams") or len(slots) or 1
            for p in draft.get("picks") or []:
                original = slots.get(p.get("draft_slot"))
                if not original or not p.get("round") or not p.get("pick_no"):
                    continue
                board[(str(draft.get("season")), p["round"], original)] = {
                    "number": f"{p['round']}.{p['pick_no'] - (p['round'] - 1) * teams:02d}",
                    "player_id": p.get("player_id"), "name": p.get("name"),
                    "position": p.get("position"), "made_by": owner.get(p.get("roster_id")),
                }
    return board


def pick_holders(log: list[dict]) -> dict:
    """(season, round, original owner) -> who holds that pick now, for every pick ever traded."""
    holder = {}
    for trade in log:
        for move in trade["moves"]:
            if move["kind"] == "pick" and move["to"]:
                holder[(move["season"], move["round"], move["original"])] = move["to"]
    return holder


def trade_table(log: list[dict]) -> dict:
    """owner_id -> trades made, what came in and went out, and who with."""
    out = defaultdict(lambda: {"trades": 0, "players_in": 0, "players_out": 0, "picks_in": 0,
                               "picks_out": 0, "faab_in": 0, "faab_out": 0, "partners": Counter()})
    for trade in log:
        for uid in trade["owners"]:
            out[uid]["trades"] += 1
            out[uid]["partners"].update(o for o in trade["owners"] if o != uid)
        for move in trade["moves"]:
            kind = {"player": "players", "pick": "picks", "faab": "faab"}[move["kind"]]
            n = move["amount"] if move["kind"] == "faab" else 1
            if move["to"]:
                out[move["to"]][kind + "_in"] += n
            if move["from"]:
                out[move["from"]][kind + "_out"] += n
    return out


def trade_loose_ends(seasons: list[dict], log: list[dict], board: dict) -> list[dict]:
    """
    Anything Sleeper shows changing hands that no trade explains - a pick sent
    by someone who did not hold it, a pick made in the draft by someone the
    trades never gave it to, or a player moved between teams by the
    commissioner. Each is the sign of a deal done by hand that belongs in
    league.config.json's manual_trades.
    """
    ends, holder = [], {}
    for trade in log:
        for move in trade["moves"]:
            if move["kind"] != "pick":
                continue
            key = (move["season"], move["round"], move["original"])
            if move["from"] != holder.get(key, move["original"]):
                ends.append({"kind": "sent", "pick": key, "trade": trade,
                             "sender": move["from"], "holder": holder.get(key, move["original"])})
            holder[key] = move["to"]
    for key, made in sorted(board.items()):
        if made["made_by"] and made["made_by"] != holder.get(key, key[2]):
            ends.append({"kind": "made", "pick": key, "made": made, "holder": holder.get(key, key[2])})

    by_hand = {(m["player_id"], m["from"], m["to"])
               for t in log if t["manual"] for m in t["moves"] if m["kind"] == "player"}
    for season in seasons:
        owner = _owners(season)
        for items in (season.get("transactions") or {}).values():
            for txn in items:
                if txn.get("type") != "commissioner":
                    continue
                for pid, rid in (txn.get("adds") or {}).items():
                    giver = (txn.get("drops") or {}).get(pid)
                    if giver is None or giver == rid:
                        continue
                    if (pid, owner.get(giver), owner.get(rid)) not in by_hand:
                        ends.append({"kind": "moved", "player_id": pid, "from": owner.get(giver),
                                     "to": owner.get(rid), "when": txn.get("status_updated")})
    return ends


def conference_finish(season: dict) -> dict:
    """
    owner_id -> (division, place) for where each manager finished in their own
    conference. Matt schedules the following season's inter-conference games off
    this: last year's two fifth-placed teams meet first, the two winners last.
    """
    by_div = defaultdict(list)
    for r in season["rosters"]:
        st = r.get("settings") or {}
        by_div[str(st.get("division") or "1")].append(
            (st.get("wins", 0), _pts(st, "fpts"), r.get("owner_id"))
        )
    out = {}
    for div, rows in by_div.items():
        rows.sort(reverse=True)
        for place, (_w, _pf, owner_id) in enumerate(rows, 1):
            if owner_id:
                out[owner_id] = (div, place)
    return out


def season_table(season: dict, players: dict | None = None) -> list[dict]:
    """Final regular-season table for one season, richest first."""
    rows = []
    for r in season["rosters"]:
        st = r.get("settings") or {}
        rows.append({
            "roster_id": r["roster_id"],
            "owner_id": r.get("owner_id"),
            "division": str(st.get("division") or "1"),
            "wins": st.get("wins", 0),
            "losses": st.get("losses", 0),
            "ties": st.get("ties", 0),
            "fpts": _pts(st, "fpts"),
            "fpts_against": _pts(st, "fpts_against"),
            "max_points": _pts(st, "ppts"),
        })
    rows.sort(key=lambda r: (r["wins"], r["fpts"]), reverse=True)
    for i, row in enumerate(rows, 1):
        row["place"] = i
    return rows


# --------------------------------------------------------------------------- #
# the record books - rebuilt from the Google Sheets on the old History page
# --------------------------------------------------------------------------- #
def weekly_scores(seasons: list[dict]) -> list[dict]:
    """
    One row per side per game that counts - regular season, playoffs and toilet
    bowl alike, as Matt's sheets have it. A side yet to score is left out.
    """
    out = []
    for season in seasons:
        owner = season["roster_owner"]
        for wk, phase, a, b in games(season):
            for (rid, pts), (opp_rid, against) in ((a, b), (b, a)):
                if pts and owner.get(rid):
                    out.append({"owner_id": owner[rid], "opponent_id": owner.get(opp_rid),
                                "points": pts, "against": against, "season": season["season"],
                                "week": wk, "phase": phase, "flex": season["flex"]})
    return out


def player_weeks(seasons: list[dict]) -> list[dict]:
    """
    Every starter's score in every game that counts. Bench points won nothing,
    and nor did a game outside both brackets in a playoff week, so neither sets
    a record however big.
    """
    out = []
    for season in seasons:
        owner = season["roster_owner"]
        for wk, phase, a, b in games(season):
            for rid, _team_points in (a, b):
                if not owner.get(rid):
                    continue
                for pid, pts in season["lineups"].get(wk, {}).get(rid, []):
                    out.append({"player_id": pid, "points": pts, "owner_id": owner[rid],
                                "season": season["season"], "week": wk, "phase": phase})
    return out


def player_totals(seasons: list[dict], players: dict) -> dict:
    """
    owner_id -> [{player_id, position, points, starts}], most points first: every
    player a manager has started, and what he scored for them in the lineup, in
    every game that counts, as player_weeks. A player is filed under his position
    in Sleeper's index, or where that is no lineup slot (Travis Hunter, a DB there
    now), under the slot he was started at.
    """
    totals = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    started_as = defaultdict(set)
    for season in seasons:
        for pid, slots in season["played_as"].items():
            started_as[pid] |= slots
    for row in player_weeks(seasons):
        tally = totals[row["owner_id"]][row["player_id"]]
        tally[0] += row["points"]
        tally[1] += 1
    out = {}
    for uid, mine in totals.items():
        rows = []
        for pid, (pts, starts) in mine.items():
            position = (players.get(pid) or {}).get("position")
            if position not in SINGLE_SLOTS:
                position = min(started_as.get(pid) or {position or ""})
            rows.append({"player_id": pid, "position": position, "points": round(pts, 2), "starts": starts})
        out[uid] = sorted(rows, key=lambda r: (-r["points"], r["starts"], r["player_id"]))
    return out


def season_records(seasons: list[dict]) -> list[dict]:
    """
    One row per manager per finished regular season, for the Dominators and the
    Loser-minators. Points are Sleeper's own season total, as on the History and
    Standings pages; summing the games can differ by a point where a stat
    correction landed late. Points per player per game divide by the starting
    slots less DEF, which puts one-flex and two-flex seasons on the same footing.
    """
    out = []
    for season in seasons:
        if not season["regular_done"]:
            continue
        tally = defaultdict(lambda: {"w": 0, "l": 0, "t": 0, "pf": 0.0, "pa": 0.0})
        for _wk, phase, a, b in games(season):
            if phase == "regular":
                for (rid, pts), (_opp, against) in ((a, b), (b, a)):
                    _log(tally[rid], pts, against)
                    tally[rid]["pf"] += pts
                    tally[rid]["pa"] += against
        in_conferences = season["era"] == "conference"
        conf = conference_finish(season) if in_conferences else {}
        table = season_table(season)
        overall = {row["owner_id"]: row["place"] for row in table}
        official = {row["roster_id"]: row["fpts"] for row in table}
        official_against = {row["roster_id"]: row["fpts_against"] for row in table}
        for rid, t in tally.items():
            uid = season["roster_owner"].get(rid)
            played = t["w"] + t["l"] + t["t"]
            if not uid or not played:
                continue
            out.append({
                "owner_id": uid, "season": season["season"],
                "division": season["roster_div"].get(rid) if in_conferences else None,
                "w": t["w"], "l": t["l"], "t": t["t"],
                "win_pct": (t["w"] + 0.5 * t["t"]) / played,
                "pf": official.get(rid, round(t["pf"], 2)),
                "pa": official_against.get(rid, round(t["pa"], 2)),
                "games": played,
                "per_player": official.get(rid, t["pf"]) / played / max(season["players"], 1),
                "regular_place": conf[uid][1] if uid in conf else overall.get(uid),
                "final_place": season["final"].get(uid),
            })
    return out


def weekly_extremes(seasons: list[dict]) -> dict:
    """
    owner_id -> {"high": n, "low": n}: how many regular-season weeks each
    manager has had the league's highest and lowest score. Only regular-season
    weeks, when all ten play; a tie counts for everyone on it. A week with a
    side yet to score (one still being played) is left out.
    """
    out = defaultdict(lambda: {"high": 0, "low": 0, "high_seasons": Counter()})
    for season in seasons:
        owner = season["roster_owner"]
        weeks = defaultdict(list)
        for wk, phase, a, b in games(season):
            if phase == "regular":
                weeks[wk] += [(owner.get(a[0]), a[1]), (owner.get(b[0]), b[1])]
        for sides in weeks.values():
            if not sides or any(not pts for _uid, pts in sides):
                continue
            top, bottom = max(p for _u, p in sides), min(p for _u, p in sides)
            for uid, pts in sides:
                if uid and pts == top:
                    out[uid]["high"] += 1
                    out[uid]["high_seasons"][season["season"]] += 1
                if uid and pts == bottom:
                    out[uid]["low"] += 1
    return dict(out)


def finals(seasons: list[dict]) -> list[dict]:
    """Every championship game played: who won, who lost, and the scores."""
    out = []
    for season in seasons:
        if not season["final"] or not season.get("title_game"):
            continue
        won, lost = season["title_game"]
        owner, game = season["roster_owner"], None
        for wk, phase, a, b in games(season):
            if phase == "playoffs" and frozenset((a[0], b[0])) == frozenset((won, lost)):
                mine, theirs = (a, b) if a[0] == won else (b, a)
                game = {"season": season["season"], "week": wk, "owner_id": owner.get(won),
                        "opponent_id": owner.get(lost), "points": mine[1], "against": theirs[1]}
        if game:
            out.append(game)
    return out


def streaks(seasons: list[dict], regular_only: bool = False) -> dict:
    """
    owner_id -> {"W": run, "L": run}: each manager's longest winning and losing
    runs, as lists of (season, week). Runs carry across seasons and through the
    playoffs and the toilet bowl. A bye is no game, so it neither extends nor
    breaks a run; a tie breaks both. Of equal runs, the first stands.

    With regular_only, the playoffs and the toilet bowl are passed over as a bye
    is: a run still carries from one regular season into the next.
    """
    results = defaultdict(list)
    for season in sorted(seasons, key=lambda s: s["season"]):
        owner = season["roster_owner"]
        for wk, phase, a, b in games(season):
            if regular_only and phase != "regular":
                continue
            for (rid, pts), (_opp, against) in ((a, b), (b, a)):
                if owner.get(rid):
                    res = "W" if pts > against else "L" if pts < against else "T"
                    results[owner[rid]].append((season["season"], wk, res))
    out = {}
    for uid, played in results.items():
        best = {"W": [], "L": []}
        run, kind = [], None
        for season, wk, res in played:
            if res != kind:
                run, kind = [], res
            run.append((season, wk))
            if res in best and len(run) > len(best[res]):
                best[res] = list(run)
        out[uid] = best
    return out


def waiver_record(seasons_transactions: list[dict], seasons: list[dict], players: dict) -> dict | None:
    """The biggest winning FAAB bid there has been. The first to reach it keeps it."""
    best = None
    for season, txns in zip(seasons, seasons_transactions):
        for wk, items in sorted((txns or {}).items(), key=lambda kv: int(kv[0])):
            for txn in items:
                if txn.get("type") != "waiver" or txn.get("status") != "complete":
                    continue
                bid = (txn.get("settings") or {}).get("waiver_bid") or 0
                if best is not None and bid <= best["bid"]:
                    continue
                adds = txn.get("adds") or {}
                pid = next(iter(adds), None)
                rid = adds.get(pid) if pid else (txn.get("roster_ids") or [None])[0]
                best = {"bid": bid, "owner_id": season["roster_owner"].get(rid),
                        "player": (players.get(pid) or {}).get("full_name") or pid,
                        "season": season["season"], "week": int(wk)}
    return best


# --------------------------------------------------------------------------- #
# team honours - rebuilt from the Honours block on the old team pages
# --------------------------------------------------------------------------- #
def best_managers(seasons: list[dict], players: dict) -> dict:
    """
    owner_id -> {season: [weeks]}, the weeks each manager was Best Manager: the
    highest score as a share of max points, which is the Awards sheet's rule in
    Matt's 2025 and 2026 workbooks. Regular season only. A tie shares the week.
    """
    out = defaultdict(lambda: defaultdict(list))
    for season in seasons:
        owner, shares = season["roster_owner"], defaultdict(dict)
        for wk, phase, a, b in games(season):
            if phase != "regular":
                continue
            for rid, pts in (a, b):
                most = optimal_points(season["squads"].get(wk, {}).get(rid), season["roster_positions"],
                                      players, season["played_as"])
                if pts and most and owner.get(rid):
                    shares[wk][owner[rid]] = round(pts / most, 9)
        for wk, week in sorted(shares.items()):
            top = max(week.values())
            for uid, share in week.items():
                if share == top:
                    out[uid][season["season"]].append(wk)
    return out


def honours(seasons: list[dict]) -> dict:
    """
    owner_id -> every honour won, newest season first, each appearing once it is
    settled and never before. From the brackets, once the placement games are
    all played: champion (with the final), the consolation bracket (7th, the
    1.01) and Loser of All Losers. From the finished regular season: the
    conference winners - the whole league's in BCE - and the top scorer, on
    Sleeper's own season total. From the finished season: its highest and lowest
    weekly scores, and its best player week. Single weeks count every game, as
    the record books do.
    """
    out = defaultdict(list)
    for season in sorted(seasons, key=lambda s: s["season"], reverse=True):
        year, final, owner = season["season"], season["final"], season["roster_owner"]

        def add(uid, kind, **detail):
            if uid:
                out[uid].append(dict(detail, kind=kind, season=year))

        if final:
            placed = {p: uid for uid, p in final.items()}
            detail = {}
            if season["title_game"]:
                won, lost = season["title_game"]
                for _wk, phase, a, b in games(season):
                    if phase == "playoffs" and frozenset((a[0], b[0])) == frozenset((won, lost)):
                        mine, theirs = (a, b) if a[0] == won else (b, a)
                        detail = {"opponent": owner.get(lost), "points": mine[1], "against": theirs[1]}
            add(placed.get(1), "champion", **detail)
            add(placed.get(season["playoff_teams"] + 1), "consolation", place=season["playoff_teams"] + 1)
            add(placed.get(len(final)), "spoon", place=len(final))

        if season["regular_done"]:
            table = season_table(season)
            if season["era"] == "conference":
                standing = conference_finish(season)
                winners = [r for r in table if standing.get(r["owner_id"], ("", 0))[1] == 1]
            else:
                winners = table[:1]
            for row in sorted(winners, key=lambda r: r["division"]):
                add(row["owner_id"], "regular", w=row["wins"], l=row["losses"], t=row["ties"],
                    division=row["division"] if season["era"] == "conference" else None)
            top = max(table, key=lambda r: r["fpts"])
            add(top["owner_id"], "top_scorer", points=top["fpts"])

        if final:
            scores = weekly_scores([season])
            for kind, pick in (("high_week", max), ("low_week", min)):
                row = pick(scores, key=lambda r: (r["points"], -r["week"] if pick is max else r["week"]))
                add(row["owner_id"], kind, points=row["points"], week=row["week"], phase=row["phase"])
            best = max(player_weeks([season]), key=lambda r: (r["points"], -r["week"]), default=None)
            if best:
                add(best["owner_id"], "player_week", player_id=best["player_id"], points=best["points"],
                    week=best["week"], phase=best["phase"])
    return out


# --------------------------------------------------------------------------- #
# playoff odds - the rest of the regular season, played out many times
# --------------------------------------------------------------------------- #
def _regular_scores(season: dict) -> dict:
    """owner_id -> every regular-season score that season."""
    out = defaultdict(list)
    for _wk, phase, a, b in games(season):
        if phase == "regular":
            for rid, pts in (a, b):
                if season["roster_owner"].get(rid):
                    out[season["roster_owner"][rid]].append(pts)
    return out


# Past seasons are no guide to how good a team is this year - dynasty rosters
# are rebuilt, and Matt's own was in 2026 - so nothing below reads a team's own
# history. Past seasons only set how much any team's scores move about, and that
# is one league-wide figure.
def weekly_swing(seasons: list[dict], year: int) -> float:
    """
    How far a score moves from one week to the next, round the team's own
    average for the season: the league's figure over the three seasons before
    this one, the same for every team.
    """
    gaps = []
    for season in seasons:
        if year - 3 <= season["season"] < year:
            for scores in _regular_scores(season).values():
                if len(scores) > 1:
                    mean = sum(scores) / len(scores)
                    gaps += [s - mean for s in scores]
    return (sum(g * g for g in gaps) / len(gaps)) ** 0.5 if gaps else 25.0


def level_doubt(seasons: list[dict], year: int) -> float:
    """
    How far a whole season can turn out from what was expected of a team, in
    points a week: the spread of the change in managers' season averages from
    one year to the next, less that year's league-wide change (the second flex
    lifted everyone in 2023), over all of history. A change between two seasons
    carries two seasons' worth of surprise, so it is divided by root two. The
    same for every team.
    """
    means = {s["season"]: {u: sum(v) / len(v) for u, v in _regular_scores(s).items() if v}
             for s in seasons if s["season"] < year}
    gaps = []
    for y in means:
        if y - 1 in means:
            changes = [means[y][u] - means[y - 1][u] for u in means[y] if u in means[y - 1]]
            if changes:
                shift = sum(changes) / len(changes)
                gaps += [c - shift for c in changes]
    return (sum(g * g for g in gaps) / len(gaps) / 2) ** 0.5 if gaps else 10.0


def scoring_level(seasons: list[dict], year: int, weight: float = 4.0) -> tuple[dict, float]:
    """
    Each team's expected score in a week Sleeper has not projected: this
    season's average, leaning on the league's until a few games are in - not on
    last season, when it may have been a different team. Returns owner_id ->
    points, and the league's average.
    """
    now = next((s for s in seasons if s["season"] == year), None)
    before = next((s for s in seasons if s["season"] == year - 1), None)
    scores = _regular_scores(now) if now else {}
    every = [p for v in scores.values() for p in v]
    if not every and before:
        every = [p for v in _regular_scores(before).values() for p in v]
    league = sum(every) / len(every) if every else 120.0
    return {uid: (sum(v) + weight * league) / (len(v) + weight) for uid, v in scores.items()}, league


def _outcomes(base: dict, fixtures: list, limit: int) -> set | None:
    """
    Every distinct set of win totals `fixtures` can leave, starting from `base`
    (roster id -> wins), each as a tuple in the order of `base`. None if there
    are more than `limit` of them.
    """
    order = list(base)
    at = {rid: i for i, rid in enumerate(order)}
    states = {tuple(base[rid] for rid in order)}
    for a, b in fixtures:
        ia, ib, step = at[a], at[b], set()
        for s in states:
            step.add(s[:ia] + (s[ia] + 1,) + s[ia + 1:])
            step.add(s[:ib] + (s[ib] + 1,) + s[ib + 1:])
        if len(step) > limit:
            return None
        states = step
    return states


def certainties(wins: dict, ties: dict, total: dict, members: dict, remaining: list,
                limit: int = 200_000) -> dict:
    """
    What the games left can no longer change, by every way they can go rather
    than by simulation: roster id -> {"playoffs": True/False, "bye": True/False}
    for each certainty, by the same rules as `playoff_field`. True is clinched
    and False is out of reach; a chance still open is left out.

    Ties on wins go on total points, and with games still to play any team can
    still outscore any other, so a tie on wins counts either way: a team has
    clinched only if it makes it however every such tie breaks. A tied game
    from here is left out of it. Empty where there are not two conferences, or
    too many ways the season can go to check (early in a season, before anyone
    can have clinched anything).

    The conferences are worked out apart, since only the games between them tie
    one to the other, and a team's fate needs no more of the other conference
    than how its third and fourth places stand on Rule 3.
    """
    divisions = sorted(members)
    if len(divisions) != 2:
        return {}
    conf = {rid: d for d in divisions for rid in members[d]}
    cross = [(a, b) for _wk, a, b in remaining if conf[a] != conf[b]]
    inside = {d: [(a, b) for _wk, a, b in remaining if conf[a] == d == conf[b]] for d in divisions}
    zero = {rid: 0 for rid in conf}
    swings = _outcomes(zero, cross, limit)
    own = {d: _outcomes({rid: 0 for rid in members[d]}, inside[d], limit) for d in divisions}
    if swings is None or None in own.values() or len(swings) * sum(map(len, own.values())) > 20 * limit:
        return {}
    order = list(zero)
    share = lambda rid, w: (w + ties[rid] / 2) / total[rid] if total[rid] else 0.0

    def ranks(table):
        # Each team's best and worst place, with ties on wins breaking any way.
        return {rid: (1 + sum(v > w for o, v in table.items() if o != rid),
                      1 + sum(v >= w for o, v in table.items() if o != rid))
                for rid, w in table.items()}

    def rule3(table):
        # The shares of the teams that could finish third and fourth, lowest and
        # highest: all the other conference needs to know for Rule 3.
        span = ranks(table)
        third = [share(rid, table[rid]) for rid, (hi, lo) in span.items() if hi <= 3 <= lo]
        fourth = [share(rid, table[rid]) for rid, (hi, lo) in span.items() if hi <= 4 <= lo]
        return min(third), max(third), min(fourth), max(fourth)

    can = {rid: {"in": False, "out": False, "bye": False, "no bye": False} for rid in conf}
    for swing in swings:
        tables = {}
        for d in divisions:
            lifted = [wins[rid] + swing[order.index(rid)] for rid in members[d]]
            tables[d] = [dict(zip(members[d], (w + n for w, n in zip(lifted, inner))))
                         for inner in own[d]]
        for here, there in (divisions, divisions[::-1]):
            others = {rule3(t) for t in tables[there]}
            for table in tables[here]:
                for rid, (hi, lo) in ranks(table).items():
                    mine, c = share(rid, table[rid]), can[rid]
                    c["bye"] |= hi == 1
                    c["no bye"] |= lo >= 2
                    for t3_min, t3_max, f4_min, f4_max in others:
                        # In: second or better; third unless Rule 3 removes it;
                        # fourth only if Rule 3 brings it up.
                        c["in"] |= (hi <= 2 or (hi == 3 and not (mine < 0.5 and f4_min > 0.5))
                                    or (hi == 4 and mine > 0.5 and t3_min < 0.5))
                        c["out"] |= (lo >= 5 or (lo == 4 and not (t3_max < 0.5 and mine > 0.5))
                                     or (lo == 3 and mine < 0.5 and f4_max > 0.5))
    sure = {}
    for rid, c in can.items():
        known = {}
        if not c["out"] or not c["in"]:
            known["playoffs"] = not c["out"]
        if not c["no bye"] or not c["bye"]:
            known["bye"] = not c["no bye"]
        if known:
            sure[rid] = known
    return sure


def playoff_odds(raw: dict, season: dict, history: list[dict], projections: dict | None,
                 players: dict, regular_weeks: int, sims: int = 10_000,
                 past: dict | None = None) -> dict | None:
    """
    Every team's chance of the playoffs, of a bye and of the toilet bowl, from
    playing the rest of the regular season out `sims` times on the real fixtures.

    A team's expected score in a week to come is Sleeper's projection for its
    best lineup from the players it can start (not IR, not taxi), nudged by how
    far it has beaten or missed its projections in the weeks already played, or
    its scoring average this season where there is no projection. `past` is
    those projections, owner_id -> {week: points}, as each week's power ranking
    fixed them; the feed itself only looks forward. Each run then gives every team a season-long drift from
    that (level_doubt) and every game its own luck (weekly_swing), both the
    league's figures rather than the team's: a team's past is no guide to a
    rebuilt roster. Games already played count as they finished; a week in
    progress is played out in full. Each run is ranked by the rulebook
    (para 70: wins, then total points) and the six places go as para 71 has it:
    the conference winners get the bye, second place is in, and third place is
    in unless Rule 3 hands the spot to the other conference's fourth.

    `raw` is the current season as fetched and `season` is it indexed. The seed
    is fixed, so a build gives the same odds from the same data. None once the
    regular season is over, or where there are not two conferences.
    """
    owner, div = season["roster_owner"], season["roster_div"]
    divisions = sorted(set(div.values()))
    if len(divisions) != 2:
        return None
    teams = [rid for rid in owner if owner[rid]]
    wins, losses, ties, pf = ({rid: 0 for rid in teams} for _ in range(4))
    played, scored = set(), defaultdict(dict)
    for wk, phase, (ra, pa), (rb, pb) in games(season):
        if phase != "regular" or ra not in wins or rb not in wins:
            continue
        played.add(wk)
        scored[ra][wk], scored[rb][wk] = pa, pb
        pf[ra] += pa
        pf[rb] += pb
        if pa == pb:
            ties[ra] += 1
            ties[rb] += 1
        else:
            won, lost = (ra, rb) if pa > pb else (rb, ra)
            wins[won] += 1
            losses[lost] += 1

    remaining = []
    for wk, entries in (raw.get("matchups") or {}).items():
        if int(wk) > regular_weeks or int(wk) in played:
            continue
        paired = defaultdict(list)
        for entry in entries:
            if entry.get("matchup_id") is not None and entry["roster_id"] in wins:
                paired[entry["matchup_id"]].append(entry["roster_id"])
        remaining += [(int(wk), *pair) for pair in paired.values() if len(pair) == 2]
    if not remaining:
        return None

    year = season["season"]
    everything = [season] + list(history)
    swing = weekly_swing(everything, year)
    doubt = level_doubt(everything, year)
    level, league = scoring_level(everything, year)
    projected = (projections or {}).get("weeks") or {} if str((projections or {}).get("season")) == str(year) else {}
    startable = {}
    for r in raw.get("rosters") or []:
        away = set(r.get("reserve") or []) | set(r.get("taxi") or [])
        startable[r["roster_id"]] = [p for p in r.get("players") or [] if p not in away]

    weeks = sorted({wk for wk, _a, _b in remaining})
    best_by, weeks_projected = defaultdict(dict), 0
    for wk in weeks:
        week = projected.get(str(wk)) or {}
        weeks_projected += bool(week)
        for rid in teams:
            best = optimal_points({p: week[p] for p in startable.get(rid, []) if p in week},
                                  season["roster_positions"], players, season["played_as"]) if week else 0
            if best:
                best_by[rid][wk] = best
    games_played = {rid: wins[rid] + losses[rid] + ties[rid] for rid in teams}
    # The projection, nudged by how far the team has beaten or missed its own
    # projections in the weeks already played: nothing in week one, about half
    # by midway. A manager who keeps beating or missing Sleeper's numbers shows
    # up here. The gap is taken week by week against what was projected at the
    # time, never against the weeks still to come: compared with those, a star's
    # injury would lower the projection and raise the gap, and the nudge would
    # hand back part of what the injury took away.
    expected = {}
    for rid in teams:
        mine, then = best_by[rid], (past or {}).get(owner[rid]) or {}
        gaps = [pts - float(then[wk]) for wk, pts in scored[rid].items() if then.get(wk)]
        n = len(gaps)
        lean = n / (n + 8) * sum(gaps) / n if n else 0.0
        for wk in weeks:
            expected[(rid, wk)] = mine[wk] + lean if wk in mine else level.get(owner[rid], league)
    fixtures = [(a, b, expected[(a, wk)], expected[(b, wk)]) for wk, a, b in remaining]
    total = {rid: games_played[rid] + sum(rid in (a, b) for _wk, a, b in remaining) for rid in teams}
    members = {d: [rid for rid in teams if div[rid] == d] for d in divisions}

    rng = random.Random(int(year) * 100 + len(played))
    tally = {rid: {"playoffs": 0, "bye": 0, "wins": 0} for rid in teams}
    for _ in range(sims):
        w, p = dict(wins), dict(pf)
        # How this run's season goes for each team against what was expected of it.
        form = {rid: rng.gauss(0.0, doubt) for rid in teams}
        for a, b, mean_a, mean_b in fixtures:
            score_a, score_b = rng.gauss(mean_a + form[a], swing), rng.gauss(mean_b + form[b], swing)
            p[a] += score_a
            p[b] += score_b
            w[a if score_a > score_b else b] += 1
        table = {d: sorted(members[d], key=lambda rid: (w[rid], p[rid]), reverse=True) for d in divisions}
        byes, through = playoff_field(
            table, {rid: (w[rid] + ties[rid] / 2) / total[rid] for rid in teams})
        for rid in byes:
            tally[rid]["bye"] += 1
        for rid in through:
            tally[rid]["playoffs"] += 1
        for rid in teams:
            tally[rid]["wins"] += w[rid]

    # What no result left can change, worked out exactly. The simulation agrees
    # with these, but only a proof can say "clinched".
    sure = certainties(wins, ties, total, members, remaining)
    for rid, known in sure.items():
        for key in known:
            tally[rid][key] = sims if known[key] else 0

    return {
        "sims": sims,
        "weeks_left": len({wk for wk, _a, _b in remaining}),
        "weeks_projected": weeks_projected,
        "swing": swing,
        "doubt": doubt,
        "teams": {owner[rid]: {
            "playoffs": t["playoffs"] / sims, "bye": t["bye"] / sims,
            "toilet": 1 - t["playoffs"] / sims, "wins": t["wins"] / sims,
            "w": wins[rid], "l": losses[rid], "t": ties[rid], "games": total[rid],
            # "playoffs" and "bye" -> True (clinched) or False (out of reach),
            # for each that is settled whatever happens in the games left.
            "sure": sure.get(rid, {}),
            # Each week still to play, the score the simulation centres on.
            "expected": {wk: expected[(rid, wk)] for wk in weeks},
        } for rid, t in tally.items()},
    }


# --------------------------------------------------------------------------- #
# rest of season power rankings - the Scoreboard
# --------------------------------------------------------------------------- #
# Matt compared three ways of ranking the run-in in September 2026 and picked
# the all-play one. Like the weekly ranking it is fixed at noon UK on the
# Wednesday, and neither the method nor the figure is published on the site.
def rest_of_season(odds: dict | None) -> list | None:
    """
    The rest-of-season power ranking, best first: each team's chance of beating
    an average opponent in a week, every team played against every other in
    every regular-season week left, on the playoff odds' expected scores and
    spread. The fixture list plays no part in it, and a star's injury comes
    through in full, since his projection comes out of every week he misses.

    None without the odds, which it is drawn from, and so once the regular
    season is over.
    """
    if not odds:
        return None
    # One week's score for a team, against another's, varies by the weekly swing
    # and the season-long drift, each twice over.
    spread = math.sqrt(2 * (odds["swing"] ** 2 + odds["doubt"] ** 2))
    teams = odds["teams"]
    rows = []
    for uid, o in teams.items():
        chances = [0.5 * (1 + math.erf((mine - teams[other]["expected"][wk]) / spread / math.sqrt(2)))
                   for wk, mine in o["expected"].items()
                   for other in teams if other != uid and wk in teams[other]["expected"]]
        if chances:
            rows.append({"owner_id": uid, "allplay": round(sum(chances) / len(chances), 4)})
    if not rows:
        return None
    rows.sort(key=lambda r: r["allplay"], reverse=True)
    for i, row in enumerate(rows, 1):
        row["rank"] = i
    return rows


# --------------------------------------------------------------------------- #
# power rankings - the Scoreboard
# --------------------------------------------------------------------------- #
# Matt's workbook ranks the league afresh every week rather than running a total
# up. A week's ranking is fixed at noon UK on the Wednesday before its games and
# never moves again, whatever the projections do afterwards, so the site keeps
# each week as it was fixed rather than working it out anew on every build.
def _last_sunday(year: int, month: int) -> date:
    last = date(year, month, 31)
    return last - timedelta(days=(last.weekday() + 1) % 7)


def uk_noon(day: date) -> datetime:
    """
    Noon in London on `day`, as UTC. British Summer Time runs from the last
    Sunday in March to the last Sunday in October, so noon is 11:00 UTC through
    September and October and 12:00 UTC once the clocks go back.
    """
    summer = _last_sunday(day.year, 3) <= day < _last_sunday(day.year, 10)
    return datetime.combine(day, time(11 if summer else 12), tzinfo=timezone.utc)


def week_wednesday(year: int, week: int, state: dict | None = None) -> date:
    """
    The Wednesday a given week of the season belongs to: the day the football
    week turns over, waivers run and the power ranking is fixed. Sleeper gives
    the day the season opens - a Thursday most years, but a Wednesday in 2026 -
    so the anchor is the Wednesday on or before it, seven days a week after.
    """
    start = kickoff(year, state)
    return start - timedelta(days=(start.weekday() - 2) % 7) + timedelta(days=7 * (week - 1))


def week_window(year: int, week: int, state: dict | None = None) -> tuple:
    """
    A week's games as they fall in **British** dates, first to last. The NFL
    plays Thursday to Monday US, which is Friday to Tuesday here, and that is
    how Matt's calendar has always listed them.
    """
    thursday = week_wednesday(year, week, state) + timedelta(days=1)
    return (thursday + timedelta(days=1), thursday + timedelta(days=5))


def power_freeze(year: int, week: int, state: dict | None = None) -> datetime:
    """When a week's power ranking is fixed: noon UK on that week's Wednesday."""
    return uk_noon(week_wednesday(year, week, state))


def week_fixtures(raw: dict, week: int) -> dict:
    """roster_id -> the roster it meets in `week`, from Sleeper's own pairings."""
    paired = defaultdict(list)
    for entry in (raw.get("matchups") or {}).get(str(week)) or []:
        if entry.get("matchup_id") is not None:
            paired[entry["matchup_id"]].append(entry["roster_id"])
    return {a: b for sides in paired.values() if len(sides) == 2
            for a, b in (sides, sides[::-1])}


def week_points(raw: dict, week: int) -> dict:
    """roster_id -> what it scored in `week`. Zero where the week is unplayed."""
    return {entry["roster_id"]: round(float(entry.get("points") or 0), 2)
            for entry in (raw.get("matchups") or {}).get(str(week)) or []
            if entry.get("matchup_id") is not None}


def projected_points(raw: dict, season: dict, projections: dict | None,
                     players: dict, week: int) -> dict:
    """
    Each team's projected points for `week`: Sleeper's projection for the best
    lineup it could put out from the players it holds (not IR, not taxi). The
    workbook's Proj Points column. Empty where Sleeper has not projected that
    week, which is every week already played - the feed only looks forward.
    """
    if str((projections or {}).get("season")) != str(season["season"]):
        return {}
    week_proj = ((projections or {}).get("weeks") or {}).get(str(week)) or {}
    if not week_proj:
        return {}
    out = {}
    for r in raw.get("rosters") or []:
        away = set(r.get("reserve") or []) | set(r.get("taxi") or [])
        mine = {p: week_proj[p] for p in r.get("players") or []
                if p not in away and p in week_proj}
        out[r["roster_id"]] = optimal_points(mine, season["roster_positions"], players,
                                             season["played_as"])
    return out


def power_rankings(raw: dict, season: dict, projections: dict | None,
                   players: dict, week: int) -> list | None:
    """
    The workbook's power ranking for one week, best first. A team's score is the
    last two weeks it played and this week's projected points, averaged, less
    what its opponent is projected to score. Week one has nothing behind it, so
    it comes down to the two projections - the advantage the fixture gives you.

    None where the week cannot be worked out: no projections for it, or no
    fixtures. `raw` is the season as fetched and `season` is it indexed.
    """
    proj = projected_points(raw, season, projections, players, week)
    against = week_fixtures(raw, week)
    if not proj or not against:
        return None
    form = [week_points(raw, wk) for wk in range(max(1, week - 2), week)]
    rows = []
    for rid in sorted(proj):
        other = against.get(rid)
        if other is None or other not in proj:
            continue
        past = [p for p in (pts.get(rid) for pts in form) if p]
        rows.append({
            "roster_id": rid,
            "owner_id": season["roster_owner"].get(rid),
            "proj": proj[rid],
            "opp_proj": proj[other],
            "weeks": len(past),
            "score": round((sum(past) + proj[rid]) / (len(past) + 1) - proj[other], 2),
        })
    if not rows:
        return None
    rows.sort(key=lambda r: r["score"], reverse=True)
    for i, row in enumerate(rows, 1):
        row["rank"] = i
    return rows


# --------------------------------------------------------------------------- #
# the rookie draft order - Standings, and the Scoreboard from week 10
# --------------------------------------------------------------------------- #
def playoff_field(table: dict, share: dict) -> tuple:
    """
    The byes and the playoff places, rulebook para 71, from each conference's
    table (division -> roster ids, best first) and each team's share of its
    games won: (byes, everyone through). The conference winners get the bye and
    the top three of each conference are in, unless Rule 3 applies: a
    third-placed team below .500 gives way to the other conference's
    fourth-placed team above it.
    """
    divisions = sorted(table)
    byes = {table[d][0] for d in divisions if table[d]}
    through = {rid for d in divisions for rid in table[d][:3]}
    if len(divisions) == 2:
        for here, there in (divisions, divisions[::-1]):
            if len(table[here]) > 2 and len(table[there]) > 3:
                third, fourth = table[here][2], table[there][3]
                if share[third] < 0.5 and share[fourth] > 0.5:
                    through.discard(third)
                    through.add(fourth)
    return byes, through


def _bracket_runs(bracket: list | None, lean) -> list[dict]:
    """
    Every way a bracket can still finish, each as match number -> (winner,
    loser), with the games already played as they went. `lean(a, b)` says which
    of two teams is ahead in a game not yet decided; the first run returned has
    every such game going that way, which is the bracket as it stands.
    """
    matches = sorted(bracket or [], key=lambda m: (m.get("r") or 0, m.get("m") or 0))

    def side(match, key, done):
        if isinstance(match.get(key), int):
            return match[key]
        src = match.get(key + "_from") or {}
        if "w" in src:
            return (done.get(src["w"]) or (None, None))[0]
        if "l" in src:
            return (done.get(src["l"]) or (None, None))[1]
        return None

    runs = []

    def walk(i, done):
        if i == len(matches):
            runs.append(dict(done))
            return
        match = matches[i]
        a, b = side(match, "t1", done), side(match, "t2", done)
        if match.get("w") and match.get("l"):
            options = [(match["w"], match["l"])]
        elif a and b:
            ahead = lean(a, b)
            behind = b if ahead == a else a
            options = [(ahead, behind), (behind, ahead)]
        else:
            options = [(None, None)]
        for option in options:
            done[match["m"]] = option
            walk(i + 1, done)
        del done[match["m"]]

    walk(0, {})
    return runs


def _toilet_order(run: dict, bracket: list, max_points: dict) -> list | None:
    """
    The top picks from one run of the toilet bowl, para 34: its winner has the
    1.01 and the rest follow on max points, lowest first.
    """
    final = next((m for m in bracket if m.get("p") == 1), None)
    winner = (run.get(final["m"]) or (None, None))[0] if final else None
    if not winner:
        return None
    teams = {t for pair in run.values() for t in pair if t}
    return [winner] + sorted(teams - {winner}, key=lambda t: max_points.get(t, 0))


def _playoff_order(run: dict, bracket: list, max_points: dict) -> list | None:
    """
    The later picks from one run of the playoffs, para 36: the teams knocked out
    first pick first, each round's losers on max points, lowest first; then the
    runner-up and the champion. Placement games (for 3rd and 5th) do not count.
    """
    final = next((m for m in bracket if m.get("p") == 1), None)
    champion, runner_up = (run.get(final["m"]) or (None, None)) if final else (None, None)
    if not champion:
        return None
    out_in = {}
    for match in bracket:
        loser = (run.get(match["m"]) or (None, None))[1]
        if not match.get("p") and loser:
            out_in[loser] = match.get("r") or 0
    teams = {t for pair in run.values() for t in pair if t}
    rest = sorted(teams - {champion, runner_up},
                  key=lambda t: (out_in.get(t, 0), max_points.get(t, 0)))
    return rest + [runner_up, champion]


def rule_brackets(season: dict, table: dict, byes: set, through: set) -> tuple:
    """
    The playoff and toilet bowl brackets as the rulebook draws them, in
    Sleeper's own shape, with each game's result once its week is over.
    Sleeper's brackets are not read: Matt sets the teams in them by hand after
    week 14, and until he has, Sleeper's own seeding is wrong (November 2026).

    `table` is each conference's final standings, best first, and `byes` and
    `through` the places from `playoff_field`. Paras 72-75: 2nd plays 3rd in
    each conference and the toilet bowl's four play within their conferences,
    except under Rule 3, when the conference with an extra playoff team plays
    its 4th against the other's 2nd, and the conference a team short plays 4th
    v 5th with its 3rd against the other's 5th. In week 16 each conference
    winner meets the Divisional Round winner from its own side of the draw, the
    beaten pair play for 5th, the toilet bowl's winners for 7th and its losers
    for 9th; in week 17 the final and the game for 3rd.
    """
    divisions = sorted(table)
    if len(divisions) != 2:
        return [], []

    def pairs(a, b, odd_first):
        # Two lists of two (best first) pair off within themselves. Under Rule 3
        # it is three and one: the playoffs pair the conference's top two and
        # send its 3rd (that is, 4th) across (para 73); the toilet bowl pairs its
        # bottom two and sends its top one across (para 75).
        if len(a) == 2 and len(b) == 2:
            return [a, b]
        long, short = (a, b) if len(a) > len(b) else (b, a)
        if len(long) != 3 or len(short) != 1:
            return []
        return [long[1:], [long[0], short[0]]] if odd_first else [long[:2], [long[2], short[0]]]

    playing = pairs(*[[r for r in table[d] if r in through - byes] for d in divisions], odd_first=False)
    toilet = pairs(*[[r for r in table[d] if r not in through] for d in divisions], odd_first=True)
    if len(playing) != 2 or len(toilet) != 2 or len(byes) != 2:
        return [], []
    division_of = {r: d for d in divisions for r in table[d]}
    waiting = {}
    for bye in sorted(byes, key=lambda r: division_of[r]):
        game = max((i for i in (0, 1) if i not in waiting),
                   key=lambda i: (sum(division_of[r] == division_of[bye] for r in playing[i]), -i))
        waiting[game] = bye
    wb = [{"r": 1, "m": 1, "t1": playing[0][0], "t2": playing[0][1]},
          {"r": 1, "m": 2, "t1": playing[1][0], "t2": playing[1][1]},
          {"r": 2, "m": 3, "t1": waiting[0], "t2_from": {"w": 1}},
          {"r": 2, "m": 4, "t1": waiting[1], "t2_from": {"w": 2}},
          {"r": 2, "m": 5, "p": 5, "t1_from": {"l": 1}, "t2_from": {"l": 2}},
          {"r": 3, "m": 6, "p": 1, "t1_from": {"w": 3}, "t2_from": {"w": 4}},
          {"r": 3, "m": 7, "p": 3, "t1_from": {"l": 3}, "t2_from": {"l": 4}}]
    lb = [{"r": 1, "m": 1, "t1": toilet[0][0], "t2": toilet[0][1]},
          {"r": 1, "m": 2, "t1": toilet[1][0], "t2": toilet[1][1]},
          {"r": 2, "m": 3, "p": 1, "t1_from": {"w": 1}, "t2_from": {"w": 2}},
          {"r": 2, "m": 4, "p": 3, "t1_from": {"l": 1}, "t2_from": {"l": 2}}]
    # Results, from weeks that are over: whoever scored more that week.
    start = season["playoff_week_start"]
    for bracket in (wb, lb):
        done = {}
        for m in bracket:
            for key in ("t1", "t2"):
                src = m.get(key + "_from")
                if src:
                    m[key] = (done.get(src.get("w")) or (None, None))[0] if "w" in src \
                        else (done.get(src.get("l")) or (None, None))[1]
            scores = {rid: pts for a, b in season["fixtures"].get(start + m["r"] - 1, []) for rid, pts in (a, b)}
            a, b = m.get("t1"), m.get("t2")
            if a and b and scores.get(a) and scores.get(b) and scores[a] != scores[b]:
                m["w"], m["l"] = (a, b) if scores[a] > scores[b] else (b, a)
                done[m["m"]] = (m["w"], m["l"])
            for key in ("t1", "t2"):
                if m.get(key + "_from") and not m.get(key):
                    m.pop(key, None)
    return wb, lb


def draft_order(raw: dict, season: dict) -> dict | None:
    """
    The first round of the rookie draft this season leads to, rulebook paras
    33-36. The four teams out of the playoffs have the top four picks: the
    toilet bowl winner the 1.01, the other three on max points (Sleeper's
    regular-season potential points), lowest first. Then the playoff teams: the
    Divisional Round losers 1.05-1.06 and the Conference Championship losers
    1.07-1.08, each pair on max points, lowest first; the runner-up 1.09 and
    the champion 1.10. The same order runs through every round.

    Until the regular season is over it is the order as things stand: the
    playoff places as the tables stand, each group on max points, and no pick
    is fixed. Once it is over, the brackets are drawn from the rulebook and
    the final tables (rule_brackets; Sleeper's are set by hand and wrong until
    they are), every way they can still go is played out, and a pick is fixed
    when the same team has it in all of them. The order shown has each
    undecided game going to the team ahead in it, or, before a ball is kicked,
    the one with the better regular season.

    `raw` is the season as fetched and `season` is it indexed. Rows in pick
    order: roster_id, owner_id, pick, max_points, possible (every pick the team
    could still end up with) and fixed. None without two conferences to seed.
    """
    owner = season["roster_owner"]
    stand = {r["roster_id"]: r.get("settings") or {}
             for r in raw.get("rosters") or [] if owner.get(r["roster_id"])}
    if not stand:
        return None
    max_points = {rid: _pts(st, "ppts") for rid, st in stand.items()}
    record = {rid: (st.get("wins", 0), _pts(st, "fpts")) for rid, st in stand.items()}
    table = defaultdict(list)
    for rid, st in stand.items():
        table[str(st.get("division") or "1")].append(rid)
    if len(table) != 2:
        return None
    for members in table.values():
        members.sort(key=record.get, reverse=True)
    share = {}
    for rid, st in stand.items():
        played = st.get("wins", 0) + st.get("losses", 0) + st.get("ties", 0)
        share[rid] = (st.get("wins", 0) + st.get("ties", 0) / 2) / played if played else 0.0
    byes, through = playoff_field(table, share)
    # The brackets as the rulebook draws them, never Sleeper's (see rule_brackets).
    wb, lb = rule_brackets(season, table, byes, through) if season["regular_done"] else ([], [])

    possible = defaultdict(set)
    if season["regular_done"] and wb and lb:
        start = season["playoff_week_start"]
        weeks = [(week_fixtures(raw, wk), week_points(raw, wk)) for wk in range(start, start + 3)]

        def lean(a, b):
            for against, pts in weeks:
                if against.get(a) == b and pts.get(a, 0) != pts.get(b, 0):
                    return a if pts.get(a, 0) > pts.get(b, 0) else b
            return a if record[a] >= record[b] else b

        heads = [o for o in (_toilet_order(r, lb, max_points) for r in _bracket_runs(lb, lean)) if o]
        tails = [o for o in (_playoff_order(r, wb, max_points) for r in _bracket_runs(wb, lean)) if o]
        if not heads or not tails:
            return None
        for order in heads:
            for pick, rid in enumerate(order, 1):
                possible[rid].add(pick)
        for order in tails:
            for pick, rid in enumerate(order, len(heads[0]) + 1):
                possible[rid].add(pick)
        shown = heads[0] + tails[0]
    else:
        out = sorted(set(stand) - through, key=max_points.get)
        first_round = sorted(through - byes, key=max_points.get)
        shown = out + first_round + sorted(byes, key=max_points.get)
        # Out of the playoffs: the top picks. In them: anything from the first
        # playoff pick down, but a bye team cannot lose in the first round.
        for rid in out:
            possible[rid] = set(range(1, len(out) + 1))
        for rid in first_round:
            possible[rid] = set(range(len(out) + 1, len(shown) + 1))
        for rid in byes:
            possible[rid] = set(range(len(out) + len(first_round) // 2 + 1, len(shown) + 1))

    return {
        "settled": bool(season["regular_done"] and wb and lb),
        "rows": [{"roster_id": rid, "owner_id": owner[rid], "pick": pick,
                  "max_points": max_points[rid], "possible": sorted(possible[rid]),
                  "fixed": len(possible[rid]) == 1}
                 for pick, rid in enumerate(shown, 1)],
    }
