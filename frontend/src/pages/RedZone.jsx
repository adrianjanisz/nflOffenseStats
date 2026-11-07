import { useMemo, useState } from "react";
import DataTable, { fmt } from "../components/DataTable.jsx";
import { Segmented, Status, WINDOW_OPTIONS } from "../components/Controls.jsx";
import { useApi } from "../useApi.js";

export default function RedZone({ season, status, reloadKey }) {
  const [side, setSide] = useState("offense");
  const [win, setWin] = useState("");
  const [team, setTeam] = useState(null);

  const teams = useApi("redzone/teams", { season, side, last_n: win }, reloadKey);
  const players = useApi("redzone/players", { season, team, last_n: win, limit: 40 }, reloadKey);

  // Each team's opponent in the upcoming week, e.g. { BUF: "@ MIN", MIN: "vs BUF" }.
  const nextWeek = status?.current_week;
  const schedule = useApi("schedule", { season, week: nextWeek }, reloadKey);
  const nextOpp = useMemo(() => {
    const map = {};
    if (!nextWeek) return map;
    for (const g of schedule.data || []) {
      map[g.away_team] = `@ ${g.home_team}`;
      map[g.home_team] = `vs ${g.away_team}`;
    }
    return map;
  }, [schedule.data, nextWeek]);

  const allowed = side === "defense" ? " allowed" : "";
  const teamCols = [
    {
      key: "team",
      label: side === "offense" ? `Offense${nextWeek ? ` (wk ${nextWeek} opp)` : ""}` : "Defense",
      align: "left",
      fmt: (v) => (
        <>
          <b>{v}</b>
          {side === "offense" && nextWeek && schedule.data && (
            <span className="muted"> {nextOpp[v] || "BYE"}</span>
          )}
        </>
      ),
    },
    { key: "games", label: "G" },
    { key: "rz_drives", label: `RZ drives${allowed}` },
    { key: "rz_drives_pg", label: "RZ drv/g", heat: "high",fmt: fmt.n2 },
    { key: "rz_td_pct", label: "RZ TD%", heat: "high", fmt: fmt.pct },
    { key: "rz_att_pg", label: "RZAtt/g", title: "Red zone rush attempts per game", heat: "high", fmt: fmt.n2 },
    { key: "rz_tar_pg", label: "RZTar/g", title: "Red zone targets per game", heat: "high", fmt: fmt.n2 },
    { key: "rz_att_RB_pg", label: "RB RZAtt/g", heat: "high", fmt: fmt.n2 },
    { key: "rz_att_QB_pg", label: "QB RZAtt/g", heat: "high", fmt: fmt.n2 },
    { key: "rz_tar_RB_pg", label: "RB RZTar/g", heat: "high", fmt: fmt.n2 },
    { key: "rz_tar_WR_pg", label: "WR RZTar/g", heat: "high", fmt: fmt.n2 },
    { key: "rz_tar_TE_pg", label: "TE RZTar/g", heat: "high", fmt: fmt.n2 },
  ];

  const playerCols = [
    { key: "player_name", label: "Player", align: "left", fmt: (v) => <b>{v}</b> },
    { key: "team", label: "Team", align: "left" },
    { key: "position", label: "Pos", align: "left" },
    { key: "rz_att", label: "RZAtt", heat: "high" },
    { key: "rz_rush_td", label: "Rush TD" },
    { key: "rz_tar", label: "RZTar", heat: "high" },
    { key: "rz_rec", label: "Rec" },
    { key: "rz_rec_td", label: "Rec TD" },
    { key: "rz_opps", label: "RZ carries+tgts", heat: "high" },
    { key: "rz_opp_share", label: "Team share", heat: "high", fmt: fmt.pct },
  ];

  return (
    <section>
      <div className="controls">
        <Segmented
          label="Side"
          options={[
            { value: "offense", label: "Offense" },
            { value: "defense", label: "Defense (allowed)" },
          ]}
          value={side}
          onChange={setSide}
        />
        <Segmented label="Window" options={WINDOW_OPTIONS} value={win} onChange={setWin} />
      </div>
      <p className="hint">
        Red zone = snaps at the opponent's 20 or closer. RZAtt = rush attempts, RZTar = targets. Kneels, spikes,
        2-pt tries and nullified plays excluded. {side === "offense" ? "Click a team to see its players." : ""}
      </p>
      <Status loading={teams.loading && !teams.data} error={teams.error} />
      {teams.data && (
        <DataTable
          columns={teamCols}
          rows={teams.data}
          initialSort={{ key: "rz_drives_pg", dir: "desc" }}
          onRowClick={side === "offense" ? (r) => setTeam(r.team === team ? null : r.team) : undefined}
          selectedKey={team}
        />
      )}
      <h2 className="subhead">
        Red zone players {team ? `— ${team}` : "— league leaders"}
        {team && (
          <button className="link" onClick={() => setTeam(null)}>
            show all
          </button>
        )}
      </h2>
      <Status loading={players.loading && !players.data} error={players.error} />
      {players.data && (
        <DataTable columns={playerCols} rows={players.data} rowKey="player_id" initialSort={{ key: "rz_opps", dir: "desc" }} />
      )}
    </section>
  );
}
