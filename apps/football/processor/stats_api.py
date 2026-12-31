"""Read-only queries behind the stats page."""

PAGE_SIZE = 50
FILTERS = ("season", "period", "position", "team", "search", "scoring", "page")
SCORING = {"ppr": "fantasy_points_ppr", "standard": "fantasy_points"}
STATS = (
    "passing_yards", "passing_tds", "passing_interceptions",
    "rushing_yards", "rushing_tds",
    "receptions", "receiving_yards", "receiving_tds",
)


def rows(cursor):
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def number(params, name, default=None):
    value = params.get(name, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a whole number") from None


def filters(cursor):
    """Everything the page's drop-downs can offer."""
    cursor.execute("SELECT DISTINCT season, week, season_type FROM dbo.player_stats ORDER BY season DESC, week")
    seasons = {}
    for season, week, kind in cursor.fetchall():
        seasons.setdefault(season, []).append({"week": week, "type": kind})
    cursor.execute("SELECT DISTINCT position FROM dbo.player_stats WHERE position IS NOT NULL ORDER BY position")
    positions = [row[0] for row in cursor.fetchall()]
    cursor.execute("SELECT DISTINCT team FROM dbo.player_stats WHERE team IS NOT NULL ORDER BY team")
    teams = [row[0] for row in cursor.fetchall()]
    return {
        "seasons": [{"season": season, "weeks": weeks} for season, weeks in seasons.items()],
        "positions": positions,
        "teams": teams,
    }


def players(cursor, params):
    """Players ranked by fantasy points. period is REG, POST or a week number."""
    where, values = ["season = ?"], [number(params, "season")]
    period = params.get("period", "REG")
    if period in ("REG", "POST"):
        where.append("season_type = ?")
        values.append(period)
    else:
        where.append("week = ?")
        values.append(number(params, "period"))
    for name in ("position", "team"):
        if params.get(name):
            where.append(f"{name} = ?")
            values.append(params[name])
    if params.get("search"):
        where.append("CHARINDEX(?, player_display_name) > 0")
        values.append(params["search"][:50])

    scoring = params.get("scoring", "ppr")
    if scoring not in SCORING:
        raise ValueError("scoring must be ppr or standard")
    page = max(number(params, "page", 1), 1)

    # Only fixed names go into the SQL text. Everything from the visitor is a ?.
    totals = ", ".join(f"SUM({name}) AS {name}" for name in STATS)
    cursor.execute(
        f"""
        WITH matches AS (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY player_id ORDER BY week DESC) AS latest
            FROM dbo.player_stats WHERE {" AND ".join(where)}
        )
        SELECT player_id, MAX(player_display_name) AS name,
               MAX(CASE WHEN latest = 1 THEN position END) AS position,
               MAX(CASE WHEN latest = 1 THEN team END) AS team,
               COUNT(*) AS games, ROUND(SUM({SCORING[scoring]}), 2) AS points, {totals},
               COUNT(*) OVER () AS total
        FROM matches GROUP BY player_id
        ORDER BY points DESC, name, player_id
        OFFSET ? ROWS FETCH NEXT {PAGE_SIZE} ROWS ONLY
        """,
        *values,
        (page - 1) * PAGE_SIZE,
    )
    found = rows(cursor)
    total = found[0]["total"] if found else 0
    for player in found:
        del player["total"]
    return {"players": found, "total": total, "page": page, "page_size": PAGE_SIZE}


def player_weeks(cursor, player_id, params):
    """One player's season, a row per week."""
    scoring = params.get("scoring", "ppr")
    if scoring not in SCORING:
        raise ValueError("scoring must be ppr or standard")
    cursor.execute(
        f"""
        SELECT week, season_type, team, opponent_team, ROUND({SCORING[scoring]}, 2) AS points, {", ".join(STATS)}
        FROM dbo.player_stats WHERE player_id = ? AND season = ? ORDER BY week
        """,
        player_id,
        number(params, "season"),
    )
    return {"weeks": rows(cursor)}
