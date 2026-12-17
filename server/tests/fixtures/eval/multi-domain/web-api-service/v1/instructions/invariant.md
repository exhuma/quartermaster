## Invariants

- Every endpoint validates its input and returns JSON errors.
- Configuration comes from the environment, never from code.
- A service is not live until its health check passes.
