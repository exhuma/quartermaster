# Multi-domain fixture catalog

A small kit catalog for measuring kit selection when one deployment serves
kits for several domains. `QM_KITS_ROOT` (or `--kits-root`) can point at
this folder; nothing else in the test suite reads it.

It holds three domains, declared in `domains.toml`:

- `software-development`: application teams (web APIs, releases,
  monitoring, incidents, database migrations);
- `network-operations`: a service provider's network team (customer
  service provisioning, change windows, NOC monitoring, outages, router
  configuration);
- `transit-operations`: a bus and tram operator (service changes,
  timetable releases, passenger alerts, disruptions, crew scheduling).

Each domain has five kits, tagged in their `index.toml` with
`domains = [...]`. Three kits are untagged and fit any domain:
`documentation-writing`, `version-control` and `change-communication`.

The kits deliberately share vocabulary across domains: "deploy a new
service", "release", "alerts", "monitoring", "incident", "rollback",
"route", "customers". The task text alone cannot pick the right kit;
the context of the team asking can.

`eval-cases.yaml` holds the cases: the same task with the context of
teams from different domains (`paired`), tasks whose kit is untagged or
from another domain than the context (`cross`), and tasks without
context (`no-context`). The measurements are in
[`../CONTEXT-RESULTS.md`](../CONTEXT-RESULTS.md).

The kits are fiction written for this measurement, not guidance to
follow; their bodies are a few lines each.
