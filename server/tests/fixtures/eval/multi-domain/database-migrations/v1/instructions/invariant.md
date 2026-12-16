## Invariants

- Every schema change is a versioned migration script.
- A migration must run on a live database without locking it.
- Never drop a column the running code still reads.
