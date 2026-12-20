"use client";

import { useState } from "react";
import {
  EMPTY_BOARD,
  applyMove,
  chooseComputerMove,
  getOutcome,
  type Board,
} from "@/lib/tictactoe";

export function TicTacToe() {
  const [board, setBoard] = useState<Board>(EMPTY_BOARD);
  const outcome = getOutcome(board);
  const finished = outcome !== null;

  const statusText =
    outcome === "X"
      ? "You win! Nice moves."
      : outcome === "O"
        ? "Andaaz takes this round."
        : outcome === "draw"
          ? "It's a draw. Tasty effort!"
          : "Your turn — you're X";

  function handleCell(index: number) {
    if (finished || board[index] !== null) return;

    let next = applyMove(board, index, "X");
    if (getOutcome(next) === null) {
      const reply = chooseComputerMove(next);
      if (reply >= 0) {
        next = applyMove(next, reply, "O");
      }
    }
    setBoard(next);
  }

  function reset() {
    setBoard(EMPTY_BOARD);
  }

  return (
    <section
      aria-label="Tic-Tac-Toe while you wait"
      className="rounded-lg bg-surface-container-low border border-outline-variant p-gutter-md flex flex-col gap-gutter-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
        <div className="flex items-center gap-gutter-sm">
          <span className="material-symbols-outlined text-title-lg text-primary" aria-hidden="true">
            grid_view
          </span>
          <h3 className="font-headline text-title-md text-on-surface">
            While you wait: Tic-Tac-Toe
          </h3>
        </div>
        <button
          type="button"
          onClick={reset}
          className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-surface-container-lowest border border-outline-variant text-on-surface font-label text-label-sm hover:bg-surface-container transition-colors duration-state-change cursor-pointer"
        >
          <span className="material-symbols-outlined text-body-lg" aria-hidden="true">
            refresh
          </span>
          <span>New game</span>
        </button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
        <p className="text-body-sm text-on-surface-variant" aria-live="polite">
          {statusText}
        </p>
        <span className="font-mono text-label-sm text-on-surface-variant">
          You are X · Andaaz is O
        </span>
      </div>

      <div className="grid grid-cols-3 gap-gutter-xs max-w-[240px] w-full mx-auto" role="group" aria-label="Tic-Tac-Toe board">
        {board.map((cell, index) => (
          <button
            key={index}
            type="button"
            onClick={() => handleCell(index)}
            disabled={cell !== null || finished}
            aria-label={`Cell ${index + 1}${cell ? `, ${cell}` : ", empty"}`}
            className={`aspect-square rounded-md border border-outline-variant bg-surface-container-lowest flex items-center justify-center font-headline text-headline-md transition-colors duration-state-change ${
              cell === null && !finished
                ? "hover:border-primary hover:bg-surface-container cursor-pointer"
                : "cursor-default"
            } ${cell === "X" ? "text-primary" : cell === "O" ? "text-on-surface-variant" : "text-on-surface"}`}
          >
            {cell === "X" ? "X" : cell === "O" ? "O" : ""}
          </button>
        ))}
      </div>
    </section>
  );
}
