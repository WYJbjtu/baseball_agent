"""Public vocabulary only. Header names in private exports are never SQL grants."""

SAVANT_GRAIN = (
    'Savant season + game_type + player_id (all clubs) + position + board + metric. '
    'Check available OAA, FRV and components by board and through_date. Filter one scope '
    'before joins. Never add ALL to position splits, FRV to components or repeated workloads.'
)
SAVANT_NOTES = {
    'season': 'Year of this single-season export.',
    'game_type': 'R regular season only in this import version.',
    'player_id': 'Source MLBAM ID. Reduce both sources to player, season and competition before joining.',
    'position': 'Requested leaderboard split or ALL. Tracking roles can differ from lineup positions.',
    'board': 'Savant leaderboard. throwing_all includes base splits throwing_2b and throwing_3b.',
    'metric': 'oaa (range), frv (total), *_runs components, blocks_above_average or cs_above_average. '
              'Some components repeat across boards. Check measured coverage.',
    'through_date': 'Operator-verified cutoff of the export, independent of local pitch and log spans.',
    'qualifier': 'Leaderboard selection (qualified, all or min_N). Missing players may be filtered out.',
    'value': 'Published cumulative value, positive favors defense. NULL unknown, zero is measured.',
    'unit': 'outs, runs, blocks or caught_stealings above average. Never sum unlike metrics.',
    'opportunities': 'Optional source workload for the board scope, repeated per metric. NULL if unknown.',
    'opportunity_unit': 'Board-specific unit. defensive_outs / 3 = innings of exposure, not chances.',
}
SAVANT_FIELDS = list(SAVANT_NOTES)
