"""Read-only queries behind the web pages."""

PAGE_SIZE = 50
FILTERS = ("season", "period", "position", "team", "opponent", "search", "scoring", "page")
SCORING = {"ppr": "fantasy_points_ppr", "standard": "fantasy_points"}
STATS = (
    "passing_yards", "passing_tds", "passing_interceptions",
    "rushing_yards", "rushing_tds",
    "receptions", "receiving_yards", "receiving_tds",
)

RECENT_GAMES = 8
# How many scores per game count towards what a team allows to each position.
TOP_SCORES = {"QB": 1, "RB": 2, "WR": 2, "TE": 1}
# How much of the opponent's difference from the league average to apply: 0 is
# none, 1 is all. In a test on 2025 and 2026 games, 0.25 came closest to the real
# scores and 1 did worse than ignoring the opponent. Projections.jsx and the
# README describe this value, so change them too.
MATCHUP_WEIGHT = 0.25


def rows(cursor):
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def number(params, name, default=None):
    value = params.get(name, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a whole number") from None


def points_column(params):
    scoring = params.get("scoring", "ppr")
    if scoring not in SCORING:
        raise ValueError("scoring must be ppr or standard")
    return SCORING[scoring]


def page_of(found, page):
    """One page of rows. Each row carries the total, which moves to the top."""
    total = found[0]["total"] if found else 0
    for player in found:
        del player["total"]
    return {"players": found, "total": total, "page": page, "page_size": PAGE_SIZE}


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

    points = points_column(params)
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
               COUNT(*) AS games, ROUND(SUM({points}), 2) AS points, {totals},
               COUNT(*) OVER () AS total
        FROM matches GROUP BY player_id
        ORDER BY points DESC, name, player_id
        OFFSET ? ROWS FETCH NEXT {PAGE_SIZE} ROWS ONLY
        """,
        *values,
        (page - 1) * PAGE_SIZE,
    )
    return page_of(rows(cursor), page)


def player_weeks(cursor, player_id, params):
    """One player's season, a row per week."""
    points = points_column(params)
    cursor.execute(
        f"""
        SELECT week, season_type, team, opponent_team, ROUND({points}, 2) AS points, {", ".join(STATS)}
        FROM dbo.player_stats WHERE player_id = ? AND season = ? ORDER BY week
        """,
        player_id,
        number(params, "season"),
    )
    return {"weeks": rows(cursor)}


def projections(cursor, params):
    """Each player's average over their last games, adjusted for the opponent.

    A team that allows more than the league average to a position raises the
    projection, and one that allows less lowers it. Fullbacks count as RB.
    """
    points = points_column(params)
    page = max(number(params, "page", 1), 1)
    where, values = ["1 = 1"], [params.get("opponent") or None]
    if params.get("position"):
        where.append("p.position = ?")
        values.append(params["position"])
    if params.get("search"):
        where.append("CHARINDEX(?, p.name) > 0")
        values.append(params["search"][:50])

    positions = ", ".join(f"'{position}'" for position in TOP_SCORES)
    top = " ".join(f"WHEN '{position}' THEN {count}" for position, count in TOP_SCORES.items())
    cursor.execute(
        f"""
        WITH games AS (
            SELECT player_id, player_display_name, position_group AS position, team, opponent_team, season, week,
                   {points} AS points,
                   ROW_NUMBER() OVER (PARTITION BY player_id ORDER BY season DESC, week DESC) AS latest
            FROM dbo.player_stats WHERE position_group IN ({positions})
        ),
        recent AS (
            SELECT player_id, MAX(CASE WHEN latest = 1 THEN player_display_name END) AS name,
                   MAX(CASE WHEN latest = 1 THEN position END) AS position,
                   MAX(CASE WHEN latest = 1 THEN team END) AS team,
                   MAX(CASE WHEN latest = 1 THEN season END) AS last_season,
                   MAX(CASE WHEN latest = 1 THEN week END) AS last_week,
                   COUNT(*) AS games, AVG(points) AS average
            FROM games WHERE latest <= {RECENT_GAMES} GROUP BY player_id
        ),
        faced AS (
            SELECT opponent_team, position, points,
                   DENSE_RANK() OVER (PARTITION BY opponent_team, position ORDER BY season DESC, week DESC) AS game,
                   ROW_NUMBER() OVER (PARTITION BY opponent_team, position, season, week ORDER BY points DESC) AS place
            FROM games
        ),
        defenses AS (
            SELECT opponent_team, position, AVG(points) AS allowed,
                   AVG(AVG(points)) OVER (PARTITION BY position) AS league
            FROM faced WHERE game <= {RECENT_GAMES} AND place <= CASE position {top} END
            GROUP BY opponent_team, position
        ),
        matchups AS (
            SELECT position, allowed, league, 1 + {MATCHUP_WEIGHT} * (allowed / NULLIF(league, 0) - 1) AS factor
            FROM defenses WHERE opponent_team = ?
        )
        SELECT p.player_id, p.name, p.position, p.team, p.last_season, p.last_week, p.games,
               ROUND(p.average, 2) AS average, ROUND(m.allowed, 2) AS allowed, ROUND(m.league, 2) AS league,
               ROUND(m.factor, 4) AS factor, ROUND(p.average * ISNULL(m.factor, 1), 2) AS projected,
               COUNT(*) OVER () AS total
        FROM recent AS p LEFT JOIN matchups AS m ON m.position = p.position
        WHERE {" AND ".join(where)}
        ORDER BY projected DESC, name, player_id
        OFFSET ? ROWS FETCH NEXT {PAGE_SIZE} ROWS ONLY
        """,
        *values,
        (page - 1) * PAGE_SIZE,
    )
    return page_of(rows(cursor), page)
