# Public storm and blink decks

Decks used on 2026-12-17 to check the storm fixes (PR 55) and blink fixes (PRs 50 and 51) on lists other than John's.
Five are EDHREC "average deck" lists, copied from edhrec.com on 2026-12-17; one is Forge's own precon.

| File | Deck | Theme set for the test |
|---|---|---|
| `ral.txt` | Ral, Monsoon Mage (EDHREC average) | storm |
| `mizzix.txt` | Mizzix of the Izmagnus (EDHREC average) | storm |
| `quickdraw.txt` | Quick Draw, Stella Lee (Forge precon, OTC) | storm |
| `brago.txt` | Brago, King Eternal (EDHREC average) | blink |
| `roon.txt` | Roon of the Hidden Realm (EDHREC average) | blink |
| `abdel.txt` | Abdel Adrian, Gorion's Ward (EDHREC average) | blink |

`abdel.txt`: the average list carries two Backgrounds in the main deck. Far Traveler is moved to the command zone as
Abdel's Background and Inspiring Leader is replaced by a Plains.

Each deck played 12 four-player games against the elves, dragons and wizards samples, standard rules, with the AI
before PR 50 (`forge-default-22`, commit cd5f974) and with PRs 50, 51 and 55 (`forge-default-27`), same seeds.
Findings: KI-45 to KI-49 in `docs/known-issues.md`.
