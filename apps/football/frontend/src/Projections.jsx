import { useState } from "react";
import { useApi } from "./api.js";
import { Links, Pages, Search, Select, Status, points } from "./shared.jsx";

const START = { opponent: "", position: "", search: "", scoring: "ppr", page: 1 };
const POSITIONS = ["QB", "RB", "WR", "TE"];

const change = (factor) => {
  const percent = (factor - 1) * 100;
  return `${percent < 0 ? "−" : "+"}${Math.abs(percent).toFixed(1)}%`;
};

export default function Projections() {
  const [choice, setChoice] = useState(START);
  const options = useApi("filters");
  const { data, error, loading, retry } = useApi(`projections?${new URLSearchParams(choice)}`);

  // Any new filter goes back to page 1.
  const choose = (part) => setChoice((old) => ({ ...old, page: 1, ...part }));
  const { opponent } = choice;

  return (
    <>
      <header>
        <Links />
        <h1>Projected points</h1>
        <p>Each player's average over their last 8 games, moved up or down for the opponent you pick.</p>
      </header>
      <main>
        <form className="filters" onSubmit={(event) => event.preventDefault()}>
          <Search value={choice.search} onChange={(search) => choose({ search })} />
          <Select label="Opponent" value={opponent} onChange={(value) => choose({ opponent: value })}>
            <option value="">No opponent</option>
            {options.data?.teams.map((team) => (
              <option key={team}>{team}</option>
            ))}
          </Select>
          <Select label="Position" value={choice.position} onChange={(position) => choose({ position })}>
            <option value="">All positions</option>
            {POSITIONS.map((position) => (
              <option key={position}>{position}</option>
            ))}
          </Select>
          <Select label="Scoring" value={choice.scoring} onChange={(scoring) => choose({ scoring })}>
            <option value="ppr">PPR</option>
            <option value="standard">Standard</option>
          </Select>
        </form>

        {options.error && (
          <p role="alert">
            The list of opponents could not be loaded. <button onClick={options.retry}>Try again</button>
          </p>
        )}
        {!data && <Status error={error} retry={retry} />}
        {data && data.total === 0 && <p className="status">No players match these filters.</p>}
        {data && data.total > 0 && (
          <>
            <div className={loading ? "scroll busy" : "scroll"}>
              <table className="players">
                <thead>
                  <tr>
                    <th scope="col">Player</th>
                    <th scope="col">Pos</th>
                    <th scope="col">Team</th>
                    <th scope="col" className="num">Projected</th>
                    <th scope="col" className="num">Recent average</th>
                    <th scope="col" className="num">Games</th>
                    <th scope="col" className="num">Matchup</th>
                    <th scope="col" className="num">Opponent allows</th>
                    <th scope="col" className="num">League average</th>
                    <th scope="col">Last played</th>
                  </tr>
                </thead>
                <tbody>
                  {data.players.map((player) => (
                    <tr key={player.player_id}>
                      <th scope="row">{player.name}</th>
                      <td>{player.position}</td>
                      <td>{player.team}</td>
                      <td className="num points">{points(player.projected)}</td>
                      <td className="num">{points(player.average)}</td>
                      <td className="num">{player.games}</td>
                      <td className="num">{player.factor === null ? "–" : change(player.factor)}</td>
                      <td className="num">{player.allowed === null ? "–" : points(player.allowed)}</td>
                      <td className="num">{player.league === null ? "–" : points(player.league)}</td>
                      <td>
                        {player.last_season}, week {player.last_week}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pages data={data} loading={loading} onChange={(page) => choose({ page })} />
          </>
        )}
      </main>
      <footer>
        <p>
          "Opponent allows" is the average score by players at that position in the opponent's last 8 games. It counts the
          top 2 scores per game for RB and WR, and the top score for QB and TE. A quarter of the gap to the league average
          is applied to the projection.
        </p>
        <p>
          Data from <a href="https://github.com/nflverse/nflverse-data">nflverse</a>, licensed under{" "}
          <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Projections are calculated from the weekly
          data.
        </p>
      </footer>
    </>
  );
}
