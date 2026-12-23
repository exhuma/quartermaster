# Operators

Deploying and observing the hosted Quartermaster service — running the
published container image. You do not build or release the image; you pull a
published one and run it.

- **[Operations](operations.md)** — the production deployment and runbook: what
  to mount, what to set, and how to verify.
- **[Authentication](authentication.md)** — connect your identity provider
  (Keycloak, Microsoft Entra ID, …) and the clients that sign in with it.
- **[Roles and teams](teams.md)** — who may see and change which kits: roles in
  Keycloak and Entra, team catalogs, offers and mandatory kits.
- **[Kit layers](kit-layers.md)** — serve kits from several folders.
- **[Observability](observability.md)** — metrics, traces, KPIs, and the
  suggested Grafana dashboard.
- **[Upgrading](../upgrading.md)** — settings, mounts and checks to change
  when you move to a new release.

```{toctree}
:hidden:
:maxdepth: 1

operations
authentication
teams
kit-layers
observability
```
