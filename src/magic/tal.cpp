/*
  Magic Chess, a UCI chess playing engine with a Tal-inspired attacking style.
  Copyright (C) 2026 The Magic Chess developers.

  Magic Chess is free software: you can redistribute it and/or modify
  it under the terms of the GNU General Public License as published by
  the Free Software Foundation, either version 3 of the License, or
  (at your option) any later version.

  Magic Chess is distributed in the hope that it will be useful,
  but WITHOUT ANY WARRANTY; without even the implied warranty of
  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
  GNU General Public License for more details.

  You should have received a copy of the GNU General Public License
  along with this program.  If not, see <http://www.gnu.org/licenses/>.
*/

#include "tal.h"

#include <algorithm>
#include <cstdlib>
#include <initializer_list>
#include <optional>

#include "../attacks.h"
#include "../bitboard.h"
#include "../position.h"
#include "../ucioption.h"

namespace MagicChess {

using namespace Stockfish;
using namespace Stockfish::Attacks;

namespace {

Knobs gKnobs = {};

// Weights of one attacked square of the enemy king zone, per attacking piece
// type. A queen striking the zone is worth roughly two knights, a pawn is a
// cheap but meaningful contribution. Calibrated so that a typical middlegame
// attack scores ~35-55 raw units and a crushing attack ~80-100.
constexpr int ZoneWeight[PIECE_TYPE_NB] = {0, 2, 3, 3, 4, 6, 0};

// Attackers of the king square itself are worth much more than zone control.
constexpr int DirectWeight = 9;

// A dead zone: below this many raw units the position is not an attack and the
// term is silent. This keeps quiet positional play untouched.
constexpr int DeadZone = 14;

// The attacking-potential curve: (u - DeadZone)^2 / Divisor, clamped. This is
// deliberately super-linear, like Tal's own chess: two attackers are a nag,
// five are a storm.
constexpr int CurveDivisor = 58;
constexpr int CurveCap     = 115;  // centipawns

// Compensation: a material deficit can be paid for by attacking potential, but
// never completely (half of the deficit at most) and never for free.
constexpr int CompMinUnits  = 30;
constexpr int CompPerUnit   = 3;   // centipawns of compensation per unit above threshold
constexpr int CompDeficitCap = 2;  // compensation <= deficit / 2

// The gate. This is the difference between the attack Tal played and the
// attack that loses: material is only conceded when the attack it buys is
// genuinely stronger than the opponent's. The edge is our raw pressure minus
// theirs; at GuardFloor units of edge nothing is paid at all, and GuardSpan
// units above the floor pay the full compensation. Measured: without the gate
// the engine declined a recapture and went a piece down in 8 of the 18 games
// it lost, and lost 27 Elo to Stockfish 19 doing it.
constexpr int GuardFloor = -6;
constexpr int GuardSpan  = 26;

// How much of the opponent's attacking potential is subtracted. Tal defended
// as well as he attacked, so an enemy storm must count.
constexpr int DefenceScale = 3;  // out of 4

inline int MaterialOf(const Position& pos, Color c) {
    return pos.non_pawn_material(c) + pos.count<PAWN>(c) * int(PieceValue[PAWN]);
}

// Computes the attacking potential of both sides in a single pass. The two
// sides share the occupancy bitboard, which is where most of the cost lives.
void analyse_pair(const Position& pos, Pressure out[COLOR_NB]) {

    const Bitboard occ = pos.pieces();

    for (Color us : {WHITE, BLACK})
    {
        const Color  them = ~us;
        const Square ksq  = pos.square<KING>(them);

        // The king zone: the eight squares around the enemy king. Attacks on
        // these squares are what an attack is actually made of.
        const Bitboard zone = attacks_bb<KING>(ksq);

        Pressure p;

        // Pawns first: a pawn storm is the cheapest and most common lever.
        const Bitboard pawns     = pos.pieces(us, PAWN);
        const Bitboard pawnAtt   = us == WHITE ? pawn_attacks_bb<WHITE>(pawns)
                                               : pawn_attacks_bb<BLACK>(pawns);
        const Bitboard pawnZone  = pawnAtt & zone;
        Bitboard       covered  = pawnZone;
        int            units    = ZoneWeight[PAWN] * popcount(pawnZone);

        // Then the pieces. At most nine sliders/knights, so this stays cheap.
        for (PieceType pt : {KNIGHT, BISHOP, ROOK, QUEEN})
        {
            Bitboard bb = pos.pieces(us, pt);
            while (bb)
            {
                const Square   s = pop_lsb(bb);
                const Bitboard a = attacks_bb(pt, s, occ) & zone;
                covered |= a;
                units += ZoneWeight[pt] * popcount(a);
            }
        }

        // Direct attackers of the king square: the sharpest signal there is.
        const Bitboard direct = pos.attackers_to(ksq) & pos.pieces(us);
        units += DirectWeight * popcount(direct);

        p.attack = units;

        // Open lines: a rook or queen on a line through the enemy king, and a
        // king whose own pawn shield has left the building.
        const Bitboard ourRQ = pos.pieces(us, ROOK) | pos.pieces(us, QUEEN);
        const Bitboard ourBQ = pos.pieces(us, BISHOP) | pos.pieces(us, QUEEN);
        const Bitboard theirPawns = pos.pieces(them, PAWN);

        if (attacks_bb<ROOK>(ksq, occ) & ourRQ)
            p.lines += 7;
        if (attacks_bb<BISHOP>(ksq, occ) & ourBQ)
            p.lines += 6;
        if (!(file_bb(ksq) & theirPawns))
            p.lines += 5;  // the enemy king has no pawn of its own on its file
        if (!(file_bb(ksq) & (theirPawns | pos.pieces(us, PAWN))))
            p.lines += 4;  // fully open file

        // King exposure: how many flight squares does the enemy king still have
        // that we do not control?
        const Bitboard kingMoves = attacks_bb<KING>(ksq, occ) & ~pos.pieces(them);
        const int      freeSq    = popcount(kingMoves & ~covered);

        if (freeSq == 0)
            p.exposure = 26;
        else if (freeSq == 1)
            p.exposure = 18;
        else if (freeSq == 2)
            p.exposure = 8;
        else if (freeSq >= 5)
            p.exposure = -6;  // a snug king: damp the attack term slightly

        out[us] = p;
    }
}

// Raw units -> centipawns. Monotonic, super-linear, bounded.
int curve(int units) {
    if (units <= DeadZone)
        return 0;
    const int d = units - DeadZone;
    return std::min(CurveCap, d * d / CurveDivisor);
}

// Compensation for a material deficit in centipawns. `units` is our raw
// pressure and `theirUnits` the opponent's; the two only differ in that the
// gate below reads the difference. `guard` 0 restores the ungated term.
int compensation(const Position& pos, Color us, int units, int theirUnits, int guard) {
    if (units < CompMinUnits)
        return 0;

    const int deficit = MaterialOf(pos, ~us) - MaterialOf(pos, us);
    if (deficit <= 0)
        return 0;

    const int deficitCp = deficit * 100 / InternalPerPawn;
    const int raw = std::min(deficitCp / CompDeficitCap, (units - CompMinUnits + 6) * CompPerUnit);

    if (raw <= 0 || guard <= 0)
        return std::max(0, raw);

    // How much of the compensation the attack has actually earned.
    const int g      = std::min(guard, 200);
    const int conf   = std::clamp((units - theirUnits - GuardFloor) * 100 / GuardSpan, 0, 100);
    const int gated  = raw * conf / 100;

    return (raw * (200 - g) + gated * g) / 200;
}

}  // namespace


// ---------------------------------------------------------------------------

void register_options(OptionsMap& options) {

    // Every Tal* option is mirrored into the process-wide knobs. The guard keeps
    // the callback safe if it ever fires while the map is still being built.
    auto sync = [&options](const Option&) {
        if (options.count("TalFactor") && options.count("TalWindow"))
        {
            refresh(options);
            return std::optional<std::string>("Tal style layer: TalFactor="
                                              + std::to_string(knobs().factor));
        }
        return std::optional<std::string>{};
    };

    // Defaults measured, not guessed. A 52-opening match at 15000 nodes
    // showed that the evaluation term is what changes the play, while the two
    // search hooks cost more than they bought: TalSiege=50 changed no move in
    // 104 games at all, and the root tie-break scored worse than the plain
    // evaluation term. They stay available for experiments, but they are off
    // by default so the style the engine ships is an evaluation style.
    //
    // TalAttack 150 and TalGuard 200 are the second measurement. The first
    // shipped build (TalAttack 200, no guard) lost 23 Elo to Stockfish 19;
    // gating the compensation took that to -6.7, and lowering the attack
    // weight to 150 took it to +6.7 while every style metric went up with it,
    // because an engine that keeps its material attacks more often instead of
    // defending. See docs/RESULTS.md for the six-configuration grid.
    options.add("TalFactor", Option(100, 0, 200, sync));
    options.add("TalAttack", Option(150, 0, 200, sync));
    options.add("TalSacrifice", Option(150, 0, 200, sync));
    options.add("TalSiege", Option(0, 0, 200, sync));
    options.add("TalRoot", Option(0, 0, 200, sync));
    options.add("TalWindow", Option(12, 0, 50, sync));
    options.add("TalGuard", Option(200, 0, 200, sync));
    options.add("TalOrder", Option(0, 0, 200, sync));
    options.add("TalTrap", Option(0, 0, 200, sync));
    options.add("TalDepth", Option(3, 1, 5, sync));
    // Off by default. When on, every search from depth 4 upwards reports how
    // many root moves the window held and which one a tie-break picked, so the
    // root policy is observable instead of a silent guess.
    options.add("TalTrace", Option(false, sync));
}

void refresh(const OptionsMap& options) {
    gKnobs.factor    = options["TalFactor"];
    gKnobs.attack    = options["TalAttack"];
    gKnobs.sacrifice = options["TalSacrifice"];
    gKnobs.siege     = options["TalSiege"];
    gKnobs.root      = options["TalRoot"];
    gKnobs.window    = options["TalWindow"];
    gKnobs.guard     = options["TalGuard"];
    gKnobs.order     = options["TalOrder"];
    gKnobs.trap      = options["TalTrap"];
    gKnobs.depth     = options["TalDepth"];
    gKnobs.trace     = options["TalTrace"] == "true" || options["TalTrace"] == "True";
}

const Knobs& knobs() { return gKnobs; }

bool enabled() { return gKnobs.factor > 0; }

Pressure analyse(const Position& pos, Color attacker) {
    Pressure p[COLOR_NB];
    analyse_pair(pos, p);
    return p[attacker];
}

Value eval_bonus(const Position& pos) {

    if (!enabled())
        return VALUE_ZERO;

    const Color us = pos.side_to_move();

    Pressure p[COLOR_NB];
    analyse_pair(pos, p);

    const Pressure& mine   = p[us];
    const Pressure& theirs = p[~us];

    const int myUnits   = mine.total();
    const int theirUnits = theirs.total();

    // Our attacking potential, including the exposure of the enemy king.
    const int attackTerm = curve(myUnits) + mine.exposure;

    // A superior enemy attack is a real liability; Tal's attacks were only
    // sound because he saw the counter-attack coming. When we are behind on
    // material and on pressure at the same time, the counter-attack is not a
    // liability but the whole game, so it counts in full instead of 3/4.
    const int deficit   = MaterialOf(pos, ~us) - MaterialOf(pos, us);
    const int defWeight = (deficit > 0 && myUnits < theirUnits) ? 4 : DefenceScale;
    const int defenceTerm = (curve(theirUnits) + std::max(0, theirs.exposure)) * defWeight / 4;

    // Material compensation, for either side.
    const int compTerm = compensation(pos, us, myUnits, theirUnits, gKnobs.guard)
                       - compensation(pos, ~us, theirUnits, myUnits, gKnobs.guard);

    int cp = (attackTerm - defenceTerm) * gKnobs.attack / 100
           + compTerm * gKnobs.sacrifice / 100;

    cp = cp * gKnobs.factor / 100;

    // Never let the style layer decide a game on its own.
    cp = std::clamp(cp, -180, 220);

    return Value(cp * InternalPerPawn / 100);
}

bool siege(const Position& pos) {

    if (!enabled() || gKnobs.siege == 0)
        return false;

    const Color  us   = pos.side_to_move();
    const Square ksq  = pos.square<KING>(~us);
    const Bitboard att = pos.attackers_to(ksq) & pos.pieces(us);

    const int n = popcount(att);
    return n >= 2 || (n == 1 && pos.count<QUEEN>(us) > 0);
}

int order_bonus(const Position& pos, Move m) {

    if (!enabled() || gKnobs.order == 0)
        return 0;

    const Square    to = m.to_sq();
    const PieceType pt = type_of(pos.moved_piece(m));

    if (pt == KING)
        return 0;

    const Color    us   = pos.side_to_move();
    const Square   ksq  = pos.square<KING>(~us);
    const Bitboard zone = attacks_bb<KING>(ksq);

    const Bitboard hit = pt == PAWN
                       ? (us == WHITE ? pawn_attacks_bb<WHITE>(square_bb(to))
                                      : pawn_attacks_bb<BLACK>(square_bb(to)))
                       : attacks_bb(pt, to, pos.pieces());

    return popcount(hit & zone);
}

int move_style(Position& pos, Move m) {

    if (!enabled())
        return 0;

    const Color us = pos.side_to_move();

    StateInfo st;
    pos.do_move(m, st);

    Pressure p[COLOR_NB];
    analyse_pair(pos, p);

    const int units = p[us].total();
    const int bonus = p[us].exposure + compensation(pos, us, units, p[~us].total(), gKnobs.guard);

    pos.undo_move(m);

    return curve(units) + bonus;
}

}  // namespace MagicChess