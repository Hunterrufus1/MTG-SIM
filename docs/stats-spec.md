# Stats specification

From the build plan, section 9, plus additions agreed since. Computed in `backend/app/stats/` from per-game results and event logs. Draws count as games, not wins. Every rate shows a 95% Wilson interval. Reports under 100 games carry a "rough read only" banner.

| Stat | Definition | Shown from | Status |
| --- | --- | --- | --- |
| Win rate per deck | wins / games | 10 games | Phase 1 |
| Expected win rate | 1 / players reference line | 10 | Phase 1 |
| Win turn | round of the win: mean, median, histogram | 10 | Phase 1 |
| Win rate by seat | per deck per seat, plus first-seat advantage | 100 | Phase 1 |
| Win type | combat, commander damage, noncombat (drain/burn), alt win, poison, mill, concede | 10 | Phase 1 |
| Elimination order | how often each deck is out 1st/2nd/3rd | 10 (4-player) | Phase 1 |
| Mulligans | average per game, keep-7 rate | 10 | Phase 1 |
| Game length | mean rounds and mean real time | 10 | Phase 1 |
| Draw rate | share of games ending in a draw (mostly the turn cap) | 10 | Phase 1 |
| AI reliability | heuristic blunders per 100 turns per deck | 10 | Phase 1 (badge in Phase 4) |
| **Card win rate when drawn** | for each card (not basic lands, not commanders): win rate in the games where it was drawn, the rate in games where it wasn't, and the difference | every run; cards drawn in < 30 games are flagged and hidden by default | Phase 1 (added by John) |
| Who eliminates whom | matrix A eliminated B in X% of games (credited to the controller of the last damage source) | 100 | Phase 2 |
| Significance | pairwise test of win rates, p < 0.05, plus Holm-adjusted p over all pairs | 100 | Phase 2 |
| Card impact | win rate when cast minus deck win rate; cards cast in < 30 games hidden | 1,000 | computed in Phase 1, shown from 1,000 games |

## Card win rate when drawn

- **Drawn** means the card reached its owner's hand from the library: in the kept opening hand (after mulligans and London bottoms), or drawn or tutored to hand later. A card counts once per game.
- **Excluded:** basic lands (Wastes and snow-covered basics too) and the deck's commanders.
- **Nonbasic lands** count like other cards. In card impact, and in `games_cast`, a land counts in the games its owner played it as a land drop. One fetched straight onto the battlefield counts as neither drawn nor played. Runs played before this was added keep their reports without lands.
- **Small samples:** every row carries its interval. Rows with fewer than 30 games drawn are marked `low_sample`; the report keeps them but the CLI and the web report hide them by default. In a 100-game run a typical card is drawn in about 15 to 25 of the deck's games, so most cards need 1,000-game runs to clear the bar. Reports should say so rather than show noisy numbers as findings.
- **Game length bias:** longer games draw more cards, so cards look better in decks that win long games and worse in decks that win fast. Comparing "drawn" against "not drawn" in the same deck (the `delta` column) removes the deck's overall rate, though not all of the length effect.
- **Relation to card impact:** card impact is the same idea for cards *cast*, minus the deck's win rate, shown from 1,000 games as planned. Both are stored per card (`card_game_stats`: games_drawn, wins_when_drawn, games_cast, wins_when_cast).

## Significance

The plan asks for a pairwise two-proportion test. The textbook version assumes the two samples are independent, but here both decks play the same games and at most one of them wins each game, so their win counts are negatively correlated. The test uses the multinomial variance of the difference instead:

    Var(p_a - p_b) = (p_a + p_b - (p_a - p_b)^2) / n,   z = (p_a - p_b) / sqrt(Var),   two-sided p

For a 4-player pod there are 6 pairs, so by chance alone about a quarter of pods would show at least one "significant" pair at p < 0.05. Each pair also carries `p_holm` (Holm-adjusted over the pod's pairs) and `significant_holm`. The web report leads with the Holm result.
