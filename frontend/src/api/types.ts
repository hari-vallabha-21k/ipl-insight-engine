/**
 * API types.
 *
 * These mirror the backend Pydantic schemas one-to-one (app/schemas/*.py). They
 * are the contract between the two halves of the stack; keeping them faithful
 * means a schema change on the server surfaces as a compile error here rather
 * than a runtime surprise. Fields the backend marks optional are `| null` here,
 * because the API genuinely returns null for an unqualified metric rather than
 * omitting it.
 */

// ------------------------------------------------------------------ envelope

export interface PageMeta {
  total: number;
  limit: number;
  offset: number;
  returned: number;
  has_more: boolean;
}

export interface Page<T> {
  data: T[];
  meta: PageMeta;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details: Record<string, unknown> };
}

// --------------------------------------------------------------------- teams

export interface TeamSummary {
  team_id: number;
  team_name: string;
  short_name: string;
  city: string | null;
  primary_colour: string | null;
  secondary_colour: string | null;
  is_active: boolean;
  first_season: number | null;
  last_season: number | null;
}

export interface TeamSeasonStats {
  season_year: number;
  matches_played: number;
  wins: number;
  losses: number;
  no_results: number;
  win_pct: number | null;
  net_run_rate: number | null;
  run_rate: number | null;
  economy: number | null;
  boundary_dependency_pct: number | null;
  win_pct_after_winning_toss: number | null;
}

export interface TeamDetail extends TeamSummary {
  seasons: TeamSeasonStats[];
  career_matches: number;
  career_wins: number;
  career_win_pct: number | null;
  titles: number;
}

export interface HeadToHeadRecord {
  opponent_id: number;
  opponent_name: string;
  matches_played: number;
  wins: number;
  losses: number;
  no_results: number;
  win_pct: number | null;
  first_meeting_season: number | null;
  last_meeting_season: number | null;
}

// ------------------------------------------------------------------- players

export interface PlayerSummary {
  player_id: number;
  player_name: string;
  display_name: string;
  primary_role: string;
  batting_hand: string;
  bowling_style: string;
  country: string | null;
  first_season: number | null;
  last_season: number | null;
}

export interface BattingCareer {
  innings_played: number;
  matches_played: number;
  runs: number;
  balls_faced: number;
  dismissals: number;
  not_outs: number;
  highest_score: number;
  fours: number;
  sixes: number;
  fifties: number;
  hundreds: number;
  ducks: number;
  batting_average: number | null;
  strike_rate: number | null;
  boundary_run_pct: number | null;
  dot_ball_pct: number | null;
}

export interface BowlingCareer {
  innings_bowled: number;
  matches_bowled: number;
  balls_bowled: number;
  runs_conceded: number;
  wickets: number;
  best_innings_wickets: number;
  three_wicket_hauls: number;
  five_wicket_hauls: number;
  economy: number | null;
  bowling_average: number | null;
  bowling_strike_rate: number | null;
  dot_ball_pct: number | null;
}

export interface BattingSeason {
  season_year: number;
  innings_played: number;
  runs: number;
  balls_faced: number;
  highest_score: number;
  fifties: number;
  hundreds: number;
  batting_average: number | null;
  strike_rate: number | null;
}

export interface BowlingSeason {
  season_year: number;
  innings_bowled: number;
  balls_bowled: number;
  runs_conceded: number;
  wickets: number;
  economy: number | null;
  bowling_average: number | null;
}

export interface PlayerAdvanced {
  consistency_index: number | null;
  batting_impact_total: number | null;
  batting_impact_per_100: number | null;
  bowling_impact_total: number | null;
  bowling_impact_per_100: number | null;
  clutch_rating: number | null;
  form_index: number | null;
}

export interface PlayerDetail extends PlayerSummary {
  batting: BattingCareer;
  bowling: BowlingCareer;
  batting_by_season: BattingSeason[];
  bowling_by_season: BowlingSeason[];
  advanced: PlayerAdvanced;
}

// -------------------------------------------------------------------- venues

export interface VenueSummary {
  venue_id: number;
  venue_name: string;
  city: string | null;
  country: string;
}

export interface VenueIntelligence extends VenueSummary {
  matches_hosted: number;
  first_season: number | null;
  last_season: number | null;
  avg_first_innings_score: number | null;
  highest_first_innings_score: number | null;
  highest_successful_chase: number | null;
  lowest_defended_total: number | null;
  chase_win_pct: number | null;
  bat_first_win_pct: number | null;
  toss_win_to_match_win_pct: number | null;
  spin_economy: number | null;
  pace_economy: number | null;
  spin_friendliness: number | null;
}

// ------------------------------------------------------------------- seasons

export interface SeasonSummary {
  season_year: number;
  label: string;
  start_date: string | null;
  end_date: string | null;
  num_matches: number | null;
}

export interface SeasonLeader {
  player_id: number;
  player_name: string;
  value: number;
  secondary: number | null;
}

export interface SeasonDetail extends SeasonSummary {
  champion: TeamSummary | null;
  runner_up: TeamSummary | null;
  orange_cap: SeasonLeader | null;
  purple_cap: SeasonLeader | null;
  top_run_scorers: SeasonLeader[];
  top_wicket_takers: SeasonLeader[];
}

// ------------------------------------------------------------------- matches

export interface MatchSummary {
  match_id: number;
  season_year: number;
  match_date: string;
  stage: string;
  venue_id: number;
  venue_name: string | null;
  city: string | null;
  team1_id: number;
  team1_name: string | null;
  team2_id: number;
  team2_name: string | null;
  winner_id: number | null;
  winner_name: string | null;
  result_type: string;
  result_margin: number | null;
  is_super_over: boolean;
}

export interface InningsScore {
  innings_id: number;
  innings_no: number;
  batting_team_id: number;
  batting_team_name: string | null;
  total_runs: number;
  total_wickets: number;
  legal_balls: number;
  overs: string;
  run_rate: number;
  powerplay_runs: number;
  death_runs: number;
  boundary_fours: number;
  boundary_sixes: number;
}

export interface MatchDetail extends MatchSummary {
  toss_winner_id: number | null;
  toss_winner_name: string | null;
  toss_decision: string | null;
  player_of_match_id: number | null;
  player_of_match_name: string | null;
  target_runs: number | null;
  applied_dls: boolean;
  innings: InningsScore[];
}

// ----------------------------------------------------------------- analytics

export interface BallEvent {
  ball_sequence: number;
  over_no: number;
  ball_no: number;
  over_display: string;
  striker_id: number;
  striker_name: string | null;
  bowler_id: number;
  bowler_name: string | null;
  batter_runs: number;
  total_runs: number;
  extras_type: string | null;
  is_wicket: boolean;
  is_boundary: boolean;
  runs_cumulative: number;
  wickets_cumulative: number;
  momentum: number;
  pressure_index: number;
  win_probability: number | null;
  projected_total: number | null;
}

export interface PartnershipEntry {
  wicket_number: number;
  batter_a_id: number;
  batter_a_name: string | null;
  batter_b_id: number;
  batter_b_name: string | null;
  runs: number;
  balls: number;
  run_rate: number;
  start_over: number;
  end_over: number;
  ended_by_wicket: boolean;
}

export interface InningsMomentum {
  innings_id: number;
  innings_no: number;
  batting_team_id: number;
  batting_team_name: string | null;
  target: number | null;
  balls: BallEvent[];
  partnerships: PartnershipEntry[];
}

export interface MatchMomentum {
  match_id: number;
  innings: InningsMomentum[];
}

export interface WinProbabilityState {
  balls_remaining: number;
  wickets_in_hand: number;
  runs_required: number;
  required_run_rate: number;
  win_probability: number;
}

export interface ComparisonMetric {
  metric: string;
  label: string;
  player_a: number | null;
  player_b: number | null;
  better: "a" | "b" | null;
  higher_is_better: boolean;
}

export interface HeadToHeadComparison {
  entity_a_id: number;
  entity_a_name: string;
  entity_b_id: number;
  entity_b_name: string;
  metrics: ComparisonMetric[];
}

export interface SearchResult {
  entity_type: "player" | "team" | "venue" | "season";
  entity_id: string;
  name: string;
  subtitle: string | null;
  score: number;
}

export interface SearchResponse {
  query: string;
  results: SearchResult[];
}

export interface LeaderboardEntry {
  rank: number;
  player_id: number;
  player_name: string;
  value: number;
  matches: number | null;
  context: Record<string, unknown>;
}

export interface Leaderboard {
  metric: string;
  label: string;
  qualifier: string | null;
  season_year: number | null;
  entries: LeaderboardEntry[];
}

// ----------------------------------------------------------------- dashboard

export interface DashboardKpis {
  total_matches: number;
  total_players: number;
  total_teams: number;
  total_venues: number;
  total_seasons: number;
  total_runs: number;
  total_wickets: number;
  total_boundaries: number;
  highest_team_score: number;
  avg_first_innings_score: number | null;
  chase_success_pct: number | null;
}

export interface SeasonTimelinePoint {
  season_year: number;
  matches: number;
  runs: number;
  avg_first_innings: number | null;
}

export interface HealthResponse {
  status: string;
  version: string;
  environment: string;
  database: string;
  models_loaded: Record<string, boolean>;
}
