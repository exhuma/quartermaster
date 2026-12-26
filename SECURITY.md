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

- A request to `/api`, `/kits`, `/dav` or `/metrics` gets around the
  authentication or the roles.
- A user sees a kit of a team that they are not in, or a private kit or prompt of
  another user.
- A user without the necessary role changes a `catalog.toml`.
- The sign-in bypass for development works in a production build, or on a server
  that has neither `QM_DEV_AUTH_ENABLED` nor `QM_DEV_SHARED_SECRET`.
- A write through the API or WebDAV reaches a file outside the kit catalog.

These points are not in scope:

- The content of a kit catalog.
  The operator supplies it.
- A server with `QM_AUTH_DISABLED=true`.
  This setting turns off all access control, and `/metrics` with
  `QM_METRICS_ALLOW_ANONYMOUS=true` needs no credential.
