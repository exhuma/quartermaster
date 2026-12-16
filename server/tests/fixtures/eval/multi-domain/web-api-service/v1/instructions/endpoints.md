## Endpoints and routes

- Name routes after nouns: `/orders/{id}`, not `/getOrder`.
- Validate the request body against a schema before any work.
- Return 4xx for client errors with a machine-readable code.
