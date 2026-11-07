// nflverse abbreviations that differ from ESPN's logo file names.
const ESPN_ABBR = { LA: "lar", WAS: "wsh" };

export function logoUrl(team) {
  if (!team) return null;
  const code = ESPN_ABBR[team] || team.toLowerCase();
  return `https://a.espncdn.com/i/teamlogos/nfl/500/${code}.png`;
}
