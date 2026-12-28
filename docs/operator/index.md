# Operators

These pages are for people who run a Quartermaster server.
You use the published container image and do not build it.

- **[Operations](operations.md)**: install the server, make sure that it works,
  and keep it running.
- **[Configuration](configuration.md)**: all settings, with their defaults.
- **[Authentication](authentication.md)**: connect your identity provider, such
  as Keycloak or Microsoft Entra ID, and register the clients.
- **[Roles and teams](teams.md)**: decide who sees which kits, and who
  chooses the mandatory ones.
- **[Sources and runners](sources.md)**: where the content of spaces comes from,
  and what their managers can read from.
- **[Kit layers](kit-layers.md)**: combine kits from several folders.
- **[Observability](observability.md)**: metrics, traces and the dashboard for
  Grafana.
- **[Upgrading](../upgrading.md)**: the settings and mounts to change for a
  newer release.

```{toctree}
:hidden:
:maxdepth: 1

operations
configuration
authentication
teams
sources
kit-layers
observability
```
