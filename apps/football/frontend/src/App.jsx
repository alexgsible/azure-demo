import { Fragment, useState } from "react";
import { useApi } from "./api.js";
import { Links, Pages, Search, Select, Status, count, points } from "./shared.jsx";

const STATS = [
  ["passing_yards", "Pass yds"],
  ["passing_tds", "Pass TD"],
  ["passing_interceptions", "INT"],
  ["rushing_yards", "Rush yds"],
  ["rushing_tds", "Rush TD"],
  ["receptions", "Rec"],
  ["receiving_yards", "Rec yds"],
  ["receiving_tds", "Rec TD"],
];
const START = { season: "", period: "REG", position: "", team: "", search: "", scoring: "ppr", page: 1 };
const COMMON = ["QB", "RB", "WR", "TE", "K"];

function Weeks({ player, season, scoring }) {
  const query = new URLSearchParams({ season, scoring });
  const { data, error, retry } = useApi(`players/${encodeURIComponent(player.player_id)}?${query}`);
  if (!data) return <Status error={error} retry={retry} />;
  const best = Math.max(...data.weeks.map((week) => week.points ?? 0), 1);
  return (
    <div className="scroll">
      <table className="weeks">
        <caption>
          {player.name}, {season} week by week
        </caption>
        <thead>
          <tr>
            <th scope="col">Week</th>
            <th scope="col">Opponent</th>
            <th scope="col" className="bar-head">Points</th>
            {STATS.map(([key, label]) => (
              <th scope="col" className="num" key={key}>{label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.weeks.map((week) => (
            <tr key={week.week}>
              <th scope="row">
                {week.week}
                {week.season_type === "POST" && " (playoffs)"}
              </th>
              <td>{week.opponent_team}</td>
              <td>
                <div className="bar">
                  <i style={{ width: (Math.max(week.points ?? 0, 0) / best) * 150 }} />
                  <b>{points(week.points)}</b>
                </div>
              </td>
              {STATS.map(([key]) => (
                <td className="num" key={key}>{count(week[key])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function App() {
  const [choice, setChoice] = useState(START);
  const [open, setOpen] = useState(null);
  const options = useApi("filters");

  // Any new filter goes back to page 1 and closes the open player.
  const change = (part) => {
    setChoice((old) => ({ ...old, page: 1, ...part }));
    setOpen(null);
  };

  const seasons = options.data?.seasons ?? [];
  const season = choice.season || String(seasons[0]?.season ?? "");
  const weeks = seasons.find((item) => String(item.season) === season)?.weeks ?? [];
  const positions = options.data?.positions ?? [];
  const query = new URLSearchParams({ ...choice, season });
  const { data, error, loading, retry } = useApi(season ? `players?${query}` : null);

  const empty = options.data && !seasons.length;

  return (
    <>
      <header>
        <Links />
        <h1>Football stats</h1>
        <p>NFL players ranked by fantasy points. Select a player to see each week.</p>
      </header>
      <main>
        <form className="filters" onSubmit={(event) => event.preventDefault()}>
          <Select label="Season" value={season} onChange={(value) => change({ season: value, period: "REG" })}>
            {seasons.map((item) => (
              <option key={item.season}>{item.season}</option>
            ))}
          </Select>
          <Select label="Weeks" value={choice.period} onChange={(period) => change({ period })}>
            <option value="REG">Regular season</option>
            {weeks.some((week) => week.type === "POST") && <option value="POST">Playoffs</option>}
            {weeks.map(({ week, type }) => (
              <option key={week} value={week}>
                Week {week}
                {type === "POST" && " (playoffs)"}
              </option>
            ))}
          </Select>
          <Select label="Position" value={choice.position} onChange={(position) => change({ position })}>
            <option value="">All positions</option>
            {[...COMMON.filter((p) => positions.includes(p)), ...positions.filter((p) => !COMMON.includes(p))].map((p) => (
              <option key={p}>{p}</option>
            ))}
          </Select>
          <Select label="Team" value={choice.team} onChange={(team) => change({ team })}>
            <option value="">All teams</option>
            {options.data?.teams.map((team) => (
              <option key={team}>{team}</option>
            ))}
          </Select>
          <Select label="Scoring" value={choice.scoring} onChange={(scoring) => change({ scoring })}>
            <option value="ppr">PPR</option>
            <option value="standard">Standard</option>
          </Select>
          <Search value={choice.search} onChange={(search) => change({ search })} />
        </form>

        {empty && <p className="status">No stats yet. Upload a CSV to get started.</p>}
        {!data && !empty && <Status error={error ?? options.error} retry={options.error ? options.retry : retry} />}
        {data && data.total === 0 && <p className="status">No players match these filters.</p>}
        {data && data.total > 0 && (
          <>
            <div className={loading ? "scroll busy" : "scroll"}>
              <table className="players">
                <thead>
                  <tr>
                    <th scope="col" className="num">Rank</th>
                    <th scope="col">Player</th>
                    <th scope="col">Pos</th>
                    <th scope="col">Team</th>
                    <th scope="col" className="num">Points</th>
                    <th scope="col" className="num">Games</th>
                    {STATS.map(([key, label]) => (
                      <th scope="col" className="num" key={key}>{label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.players.map((player, index) => {
                    const isOpen = open === player.player_id;
                    return (
                      <Fragment key={player.player_id}>
                        <tr className={isOpen ? "open" : undefined}>
                          <td className="num">{(data.page - 1) * data.page_size + index + 1}</td>
                          <th scope="row">
                            <button aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : player.player_id)}>
                              {player.name}
                            </button>
                          </th>
                          <td>{player.position}</td>
                          <td>{player.team}</td>
                          <td className="num points">{points(player.points)}</td>
                          <td className="num">{player.games}</td>
                          {STATS.map(([key]) => (
                            <td className="num" key={key}>{count(player[key])}</td>
                          ))}
                        </tr>
                        {isOpen && (
                          <tr className="detail">
                            <td colSpan={6 + STATS.length}>
                              <Weeks player={player} season={season} scoring={choice.scoring} />
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pages data={data} loading={loading} onChange={(page) => change({ page })} />
          </>
        )}
      </main>
      <footer>
        Data from <a href="https://github.com/nflverse/nflverse-data">nflverse</a>, licensed under{" "}
        <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Season totals are added up from the weekly
        data. Fantasy points do not include kicking.
      </footer>
    </>
  );
}
