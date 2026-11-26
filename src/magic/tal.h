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

// The "Talon" style layer: an original Magic Chess component that measures
// dynamic attacking potential and material-compensation in a position, and
// exposes it to the evaluation and the search. See docs/STYLE.md.
//
// Design goals:
//   * cheap enough to run at every evaluation (a handful of bitboard ops),
//   * strictly anti-symmetric, so evaluate(pos) == -evaluate(mirror(pos)),
//   * fully switchable: with TalFactor = 0 the engine is bit-for-bit
//     Stockfish 19 in its search behaviour (only the identity string differs),
//   * bounded: the style term can never turn a lost position into a winning
//     one on its own; compensation is capped at half of the material deficit,
//   * conditional: compensation is only paid for an attack that is actually
//     stronger than the opponent's, so the engine never throws material at a
//     dead attack. Attacking stays the best defence; it is not an excuse.

#ifndef MAGIC_TAL_H_INCLUDED
#define MAGIC_TAL_H_INCLUDED

#include <string>

#include "../types.h"

namespace Stockfish {
class Position;
class OptionsMap;
}

namespace MagicChess {

// ------------- Tunable constants (all documented in docs/STYLE.md) ----------
// Internal units: one pawn is worth 208, which is 100 centipawns for UCI.
constexpr int InternalPerPawn = 208;

// The knobs exposed as UCI options. All are percentages of the reference
// tuning, so TalFactor=0 disables the whole style layer.
struct Knobs {
    int factor      = 100;  // global intensity of the style layer
    int attack      = 100;  // weight of the attacking-potential term
    int sacrifice   = 100;  // weight of the compensation term
    int siege       = 100;  // weight of the attack-mode search relief
    int root        = 100;  // weight of the root style tie-break
    int window      = 12;   // root tie-break window in centipawns
    int guard       = 200;  // how strictly compensation demands a real attack
    int order       = 0;    // attack-first move ordering (0 = Stockfish order)
    int trap        = 0;    // root tie-break towards moves a shallow player misjudges
    int depth       = 3;    // plies the modelled opponent is allowed to see
    bool trace      = false;  // print the root tie-break decision as an info string
};

// Registers the Tal* UCI options on the engine option map.
void register_options(Stockfish::OptionsMap& options);

// Reads the current UCI option values into the process-wide knobs.
void refresh(const Stockfish::OptionsMap& options);

const Knobs& knobs();

// True when the style layer is active at all (TalFactor > 0).
bool enabled();

// ---------------------------------------------------------------------------
// Raw attacking potential of one side in a position.
struct Pressure {
    int attack   = 0;  // weighted attackers of the enemy king zone
    int lines    = 0;  // open files / diagonals towards the enemy king
    int exposure = 0;  // how few safe squares the enemy king has
    int total() const { return attack + lines; }
};

// Cost: a few bitboard lookups and one pass over sliders. Safe for eval.
Pressure analyse(const Stockfish::Position& pos, Stockfish::Color attacker);

// Evaluation correction from the side to move's point of view, in internal
// units. Includes the attacking-potential term and the compensation term.
Stockfish::Value eval_bonus(const Stockfish::Position& pos);

// Cheap predicate used by the search: the side to move has a real attack.
bool siege(const Stockfish::Position& pos);

// Style score of a root move (higher = more Tal). Makes and unmakes the move.
int move_style(Stockfish::Position& pos, Stockfish::Move m);

// Move-ordering bonus: how many squares of the enemy king zone the move
// attacks (0 when TalOrder is off or TalFactor is 0). Cheap enough for the
// move picker; it changes only the order in which moves are searched.
int order_bonus(const Stockfish::Position& pos, Stockfish::Move m);

}  // namespace MagicChess

#endif  // MAGIC_TAL_H_INCLUDED