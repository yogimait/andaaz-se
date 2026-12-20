export type Player = "X" | "O";
export type CellValue = Player | null;
export type Board = readonly CellValue[];
export type Outcome = Player | "draw" | null;

export const WIN_LINES: readonly (readonly [number, number, number])[] = [
  [0, 1, 2],
  [3, 4, 5],
  [6, 7, 8],
  [0, 3, 6],
  [1, 4, 7],
  [2, 5, 8],
  [0, 4, 8],
  [2, 4, 6],
];

export const EMPTY_BOARD: Board = Array(9).fill(null);

export function getOutcome(board: Board): Outcome {
  for (const [a, b, c] of WIN_LINES) {
    const value = board[a];
    if (value !== null && value === board[b] && value === board[c]) {
      return value;
    }
  }
  return board.every((cell) => cell !== null) ? "draw" : null;
}

export function applyMove(board: Board, index: number, player: Player): Board {
  if (index < 0 || index > 8 || board[index] !== null) {
    return board;
  }
  const next = [...board];
  next[index] = player;
  return next;
}

/** Deterministic opponent: win if possible, block, take centre, take a corner, else first empty. */
export function chooseComputerMove(board: Board): number {
  const empty = board
    .map((cell, index) => (cell === null ? index : -1))
    .filter((index) => index >= 0);
  if (empty.length === 0) return -1;

  for (const index of empty) {
    if (getOutcome(applyMove(board, index, "O")) === "O") return index;
  }
  for (const index of empty) {
    if (getOutcome(applyMove(board, index, "X")) === "X") return index;
  }
  if (board[4] === null) return 4;
  for (const corner of [0, 2, 6, 8]) {
    if (board[corner] === null) return corner;
  }
  return empty[0];
}
