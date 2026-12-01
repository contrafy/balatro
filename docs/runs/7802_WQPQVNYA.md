# Run WQPQVNYA (port 7802) — Black Deck, Gold Stake 8

Started with $4, three hands and two discards per round. Ante 1 boss: The Head (600, Hearts debuffed).

## Notable lines

- Played the Small Blind rather than skipping for an Uncommon Tag that would only pay at the next shop. Opening draw: kings and twos (Two Pair, estimated 88), with three Spades.
- The bridge accepted `SELECT_BLIND` (step 0). It then reported `state not settled after 30s: phase SELECTING_HAND` on successive reads. The discard was refused by the CLI: `NOT LEGAL NOW: DISCARD is not available in SELECTING_HAND. Nothing was sent.` The final `legal` check still showed `settled=False` and no actions.

## Outcome

Stopped at Ante 1, Small Blind, 0/300 with three hands and two discards left. The bridge answered reads, but gameplay stayed unavailable for more than two minutes; no hand was played and the game did not register a win or loss. No restart or second game.
