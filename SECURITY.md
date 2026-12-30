# Security policy

## Report a vulnerability

Do not open a public issue for a possible vulnerability.
Send an email to **exhuma@gmail.com**.

Include this information:

- the version or the commit
- the configuration, without secrets
- the steps to reproduce the problem

You get a first answer in a few days.
When a fix is available, we agree with you on when to publish the details.

## Scope

Quartermaster checks each request itself.
It does not rely on the reverse proxy for authentication.
These problems are of special interest:

- A request to `/api`, `/kits` or `/metrics` gets around the
  authentication or the roles.
- A user or an agent sees a kit or a prompt of a space that they do not get the
  kits of, or learns that it exists.
- A user changes a space that they do not manage.
- A file in a source reaches a place outside the folder of its source, or stops
  the server.
- An agent changes something, or gets rights of an admin.
- A token of the identity provider reaches the browser, a log or an answer of the
  API.

These points are not in scope:

- What a kit tells an agent.
  The managers of its space answer for it.
- A server with `QM_AUTH_DISABLED=true`.
  This setting turns off all access control, and `/metrics` with
  `QM_METRICS_ALLOW_ANONYMOUS=true` needs no credential.
