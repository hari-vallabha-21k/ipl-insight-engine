/**
 * Team colour resolver.
 *
 * The API carries each franchise's primary/secondary hex, but many derived
 * views only have a team id. This maps id -> colours with a neutral signal-blue
 * fallback so a chart never renders an uncoloured team.
 */

export interface TeamColor {
  primary: string;
  secondary: string;
}

const FALLBACK: TeamColor = { primary: "#3880FF", secondary: "#94A0BF" };

export function teamColor(
  primary: string | null | undefined,
  secondary: string | null | undefined,
): TeamColor {
  return {
    primary: primary || FALLBACK.primary,
    secondary: secondary || FALLBACK.secondary,
  };
}

export { FALLBACK as fallbackTeamColor };
