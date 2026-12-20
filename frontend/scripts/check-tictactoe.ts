import assert from "node:assert/strict";
import {
  EMPTY_BOARD,
  applyMove,
  chooseComputerMove,
  getOutcome,
  type Board,
} from "../src/lib/tictactoe.ts";

// Run from frontend/: node scripts/check-tictactoe.ts
assert.equal(getOutcome(EMPTY_BOARD), null);
assert.equal(getOutcome(["X", "X", "X", null, "O", null, "O", null, null]), "X");
assert.equal(getOutcome(["O", "X", null, "O", "X", null, "O", null, "X"]), "O");
assert.equal(
  getOutcome(["X", "O", "X", "X", "O", "O", "O", "X", "X"]),
  "draw",
);

const board: Board = ["X", "X", null, "O", "O", null, null, null, null];
assert.equal(chooseComputerMove(board), 5, "takes the winning cell");
const block: Board = ["X", "X", null, null, "O", null, null, null, null];
assert.equal(chooseComputerMove(block), 2, "blocks the player's win");
assert.equal(chooseComputerMove(EMPTY_BOARD), 4, "opens in the centre");
assert.equal(chooseComputerMove(["X", null, null, null, null, null, null, null, null]), 4);
const full: Board = ["X", "O", "X", "X", "O", "O", "O", "X", "X"];
assert.equal(chooseComputerMove(full), -1, "no move on a full board");
assert.equal(applyMove(board, 0, "O"), board, "cannot overwrite an occupied cell");
assert.deepEqual(applyMove([null, null, null, null, null, null, null, null, null], 0, "X")[0], "X");

console.log("tic-tac-toe checks passed");
