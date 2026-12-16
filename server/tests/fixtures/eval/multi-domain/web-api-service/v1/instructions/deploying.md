## Deploying a new service

- Build one container image per service and tag it with the commit.
- Add `/health` before the first deploy; the platform probes it.
- Scale to two instances so a restart never drops requests.
