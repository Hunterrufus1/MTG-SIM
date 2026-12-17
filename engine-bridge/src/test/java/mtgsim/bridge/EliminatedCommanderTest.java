package mtgsim.bridge;

import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import forge.ai.simulation.ComboLoop;
import forge.ai.simulation.GameCopier;
import forge.deck.Deck;
import forge.game.Game;
import forge.game.GameEndReason;
import forge.game.GameRules;
import forge.game.GameState;
import forge.game.GameType;
import forge.game.Match;
import forge.game.card.Card;
import forge.game.player.Player;
import forge.game.player.RegisteredPlayer;
import forge.game.zone.ZoneType;
import forge.player.GamePlayerUtil;

/**
 * A player who took commander damage from an opponent's commander, after that opponent has left the game (KI-F36: a
 * tester's four-player game ended "without a winner (error)" after two players were out). Forge's game copier threw
 * "Couldn't map" for the gone commander, and the combo loop (forge/patches/0034) copies the real game on the AI's own
 * turn, so the throw ended the game. Needs MTGSIM_FORGE_ASSETS.
 */
class EliminatedCommanderTest {
    private static String assets;

    @BeforeAll
    static void init() {
        assets = System.getProperty("mtgsim.forge.assets");
        if (assets == null || assets.isEmpty() || assets.startsWith("${")) {
            assets = null;
            return;
        }
        System.setProperty("java.awt.headless", "true");
        BridgeMain.initForge(assets);
    }

    /** Runs {@code check} on the game thread once p2, whose commander dealt p0 five damage, has lost. */
    static Throwable[] afterElimination(java.util.function.Consumer<Game> check, DeckHints p0Hints) throws Exception {
        GameRules rules = new GameRules(GameType.Commander);
        rules.setAppliedVariants(EnumSet.of(GameType.Commander));
        rules.setGamesPerMatch(1);
        List<RegisteredPlayer> players = new ArrayList<>();
        for (int seat = 0; seat < 3; seat++) {
            Deck deck = new Deck();
            if (seat == 0 && p0Hints != null) {
                p0Hints.putCombosOn(deck, GameRunner::forgeName);
            }
            RegisteredPlayer rp = new RegisteredPlayer(deck);
            rp.setStartingHand(0);
            rp.setPlayer(GamePlayerUtil.createAiPlayer("P" + seat, seat, ""));
            players.add(rp);
        }
        Match match = new Match(rules, players, "eliminated-commander");
        Game game = match.createGame();
        game.setNoGUIUser();
        GameState state = new GameState();
        state.parse(List.of("activeplayer=p0", "activephase=MAIN1", "p0life=40", "p1life=40", "p2life=40",
                "p0command=Abdel Adrian, Gorion's Ward|IsCommander",
                "p0battlefield=Phyrexian Altar;Island;Island;Island;Island;Island;Grizzly Bears",
                "p0hand=Peregrine Drake", "p0library=Plains;Plains;Plains",
                "p1battlefield=Forest", "p1library=Forest;Forest;Forest",
                "p2battlefield=Obuun, Mul Daya Ancestor|IsCommander;Forest", "p2library=Forest;Forest;Forest"));
        final Throwable[] out = new Throwable[1];
        Thread t = new Thread(() -> match.startGame(game, () -> {
            state.applyToGame(game);
            if (p0Hints != null) {
                p0Hints.apply(game.getPlayers().get(0));
            }
            Player p0 = game.getPlayers().get(0);
            Player p2 = game.getPlayers().get(2);
            Card obuun = p2.getCardsIn(ZoneType.Battlefield).stream()
                    .filter(c -> c.getName().startsWith("Obuun")).findFirst().orElseThrow();
            p0.addCommanderDamage(obuun, 5);
            p2.setLife(0, null);
            game.getAction().checkStateEffects(true);
            try {
                assertTrue(p2.hasLost(), "p2 did not lose");
                check.accept(game);
            } catch (Throwable ex) {
                out[0] = ex;
            }
            game.setGameOver(GameEndReason.Draw);
        }), "Game mtgsim eliminated commander");
        t.setDaemon(true);
        t.setUncaughtExceptionHandler((th, ex) -> out[0] = ex);
        t.start();
        t.join(TimeUnit.SECONDS.toMillis(120));
        return out;
    }

    @Test
    void gameCopyWithAGoneOpponentsCommanderDamage() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        Throwable[] err = afterElimination(game -> {
            Game copy = new GameCopier(game).makeCopy();
            Player p0 = copy.getPlayers().get(0);
            assertTrue(p0.getCommanders().size() == 1 && p0.getCommanders().get(0).getName().startsWith("Abdel"),
                    "p0's commander in the copy: " + p0.getCommanders());
        }, null);
        assertNull(err[0], () -> "the copy threw: " + err[0]);
    }

    @Test
    void comboLoopWithAGoneOpponentsCommanderDamage() throws Exception {
        assumeTrue(assets != null, "MTGSIM_FORGE_ASSETS not set");
        DeckHints hints = ComboLoopTest.combo("Abdel Adrian, Gorion's Ward", "Phyrexian Altar", "Peregrine Drake");
        Throwable[] err = afterElimination(game -> {
            Player p0 = game.getPlayers().get(0);
            ComboLoop.next(p0, new ArrayList<>(), sa -> true);
        }, hints);
        assertNull(err[0], () -> "the combo loop threw: " + err[0]);
    }
}
