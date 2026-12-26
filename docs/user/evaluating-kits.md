# Evaluating kits

The evaluation measures whether tasks find the right kits.
It answers three questions:

- Does each kit appear for the tasks that it is for?
- Does a kit take the place of another kit?
- Did a change to a description make the results better or worse?

The evaluation runs on your computer, on a folder with kits.
It needs no server, so it also works for kits that no server has yet.
Only the kits in the folder count.
You need no special role.

## Run the evaluation

1. Go to the folder that contains the kits.
2. Start the evaluation with the container image:

   ```bash
   docker run --rm --cpus 2 --memory 2g -v "$PWD:/data/kits:ro" \
     ghcr.io/exhuma/quartermaster:alpha \
     python -m app.eval --kits-root /data/kits
   ```

   Use the version tag of your server instead of `alpha`.
   `--cpus` and `--memory` keep your computer usable during the run.
3. Read the [report](#read-the-report).

At the start, the program loads the embedding model.
This takes some time before you see progress.

From a source checkout of the server, run this command in the folder `server`:

```bash
uv run --extra embeddings python -m app.eval --kits-root /path/to/kits
```

The first run downloads the embedding model.

The other examples on this page show only `python -m app.eval`.
Put the rest of one of the two commands before it.

### Options

`--kits-root FOLDER`
: The folder with the kits.
  Without this option, `QM_KITS_ROOT` applies.

`--cases catalog|authored|all`
: Which cases to run.
  The default is `all`.

`--limit N`
: Runs only the first `N` cases.

`--json`
: Prints the report as JSON.

`--baseline FILE`
: Compares this run with a saved report.
  See [Evaluating a change](#evaluating-a-change).

`--selection FILE`
: Compares ways to select kits.
  See [Comparing selection pipelines](#comparing-selection-pipelines).

`--contexts FILE`
: Measures which domains your contexts fit.
  See [Measure the domains](#measure-the-domains).

The command ends with the status 1 if a case fails.
You can therefore use it in a CI workflow.

An agent can also do the evaluation for you.
Ask it to get the prompt `catalog_evaluation` from Quartermaster and to follow
it for your folder.

## The two kinds of cases

- **Catalog cases** (`catalog`) need no work from you.
  The program makes a task from the summary of each major version, and expects
  that kit in the result.
- **Authored cases** (`authored`) are tasks that you write in
  [`eval-cases.yaml`](#eval-cases).
  They show whether the kits work with the words of real users.

Each case uses the same selection as `resolve_kits`.

## Read the report

**Failing cases** did not get the expected result:

`missing-kit`
: An expected kit is not in the result.
  Write in its summary what the kit is for, in the words of the task.
  Name its subjects in the titles and glosses of its sections.

`forbidden-kit`
: A kit is in the result that the case forbids.
  Make the summaries of the two kits more different.

`engine-drift`
: The embedding model was not available, so only keywords counted.
  Correct the installation, then run the evaluation again.

**Cross-kit interference** lists kits that have a better rank than another kit
in the case of that other kit.
Read this part even if no case fails.
If a kit appears often, its descriptions are too general.

After each change to a description, run the evaluation again.

(evaluating-a-change)=
## Evaluate a change

Compare the results before and after a change:

1. Save a report before the change:

   ```bash
   python -m app.eval --kits-root /path/to/kits --json > before.json
   ```

2. Change the kit.
3. Compare:

   ```bash
   python -m app.eval --kits-root /path/to/kits --baseline before.json
   ```

The report names the cases that fail now and those that pass now.
It also shows kits whose rank changed, and cases that you added or removed.
With `--baseline`, the command ends with the status 1 only if the change makes a
result worse.

With the container image, mount the folder of `before.json` too.

(eval-cases)=
## Write your own cases

Create the file `eval-cases.yaml` in the root of the kit catalog, beside the
folders of the kits:

```yaml
cases:
  - id: sourdough-proofing
    task: How do I proof a sourdough loaf overnight?
    kits_include: [kit-sourdough]
    kits_forbid: [kit-cakes]

  - task: What frosting holds up on a layered cake?
    kits_include: [kit-cakes]
```

`task`
: Required.
  The task in the words of a user.

`id`
: Optional.
  A name for the report.

`context`
: Optional.
  What the work is about, as an agent passes it.

`kits_include`
: Optional.
  Kits that must be in the result.

`kits_forbid`
: Optional.
  Kits that must not be in the result.

To run only these cases, use `--cases authored`.

### Cases with a context

If your catalog has
[domains](authoring-kits.md#domains-kits-for-different-fields), write the same task with different contexts.
Each case expects the kit of its own domain and forbids the kits of the others:

```yaml
cases:
  - id: deploy-service-app-team
    task: Deploy a new user-service to handle incoming requests
    context: We build and run the web shop of an online bookstore, a FastAPI backend with a PostgreSQL database.
    kits_include: [web-api-service]
    kits_forbid: [service-provisioning]

  - id: deploy-service-network-team
    task: Deploy a new user-service to handle incoming requests
    context: Network team of an internet provider. We provision customer internet access and VPNs.
    kits_include: [service-provisioning]
    kits_forbid: [web-api-service]
```

Also write these cases:

- a context, and a kit without a domain that the task needs;
- a task without a context.

### Measure the domains

This run measures only whether the descriptions of your domains fit the contexts
of your users.

1. List contexts with the domains that they belong to, for example in
   `contexts.yaml`:

   ```yaml
   cases:
     - id: shop-api
       kind: coding
       split: tuning
       domains: [software-development]
       context: Building a Python web API for a small shop.
     - id: dinner
       kind: household
       split: tuning
       domains: []
       context: Planning meals and shopping for a private household.
   ```

   `kind` and `split` are required.
   They are labels of your choice, and the report has one group for each.
2. Run the measurement:

   ```bash
   python -m app.eval --kits-root /path/to/kits --contexts contexts.yaml
   ```

3. Look at the contexts that missed their domain.
   Their agents lose kits that they need.
   Add a phrase to the
   [description of the domain](authoring-kits.md#describe-a-domain) that is near
   to these contexts.

`unsure` counts the contexts that fit no domain clearly.
Their agents must judge.
This run always ends with the status 0.

## Evaluate the catalog of a server

A server can evaluate the kits that it has now.
Every signed-in user can start this evaluation.
It covers the shared kits that this user can see, but no private kits.
Only this user can read the result.

- **With an agent**: tell it to call the tool `evaluate_catalog`.
  It takes `cases` and `limit`, as the command does.
- **With the REST API**: send `POST /api/eval/resolution`.
  The response has a `job_id`.
  Then read `GET /api/eval/resolution/{job_id}` until the `status` is
  `completed` or `failed`.
  The report is in `report`.
  A restart of the server deletes the jobs.

The server reads `eval-cases.yaml` only from the folder of `QM_KITS_ROOT`.

## Comparing selection pipelines

This part is for people who work on the selection of the server.
It is not necessary for authors of kits.

```bash
python -m app.eval --kits-root /path/to/kits --selection cases.yaml
```

The run compares the pipelines `hybrid` and `hybrid+rerank` and prints figures
for each: recall, precision, MRR and the size of the response.
For cases with `kits_forbid`, it has two more:

`forbid@1`
: The share of cases with a forbidden kit in first place.
  A lower value is better.

`ordered`
: The share of cases with all expected kits before all forbidden kits.
  A higher value is better.

`--pipeline NAME` runs only the named pipeline, and you can use it more than
once.
`--no-self-probes` leaves out the catalog cases.
The run always ends with the status 0.

:::{note}
`hybrid+rerank` does not call a language model.
It uses a stand-in that keeps the order of the kits.
Its figures thus say nothing about the quality of your model.
:::

The results for the cases of the project are in the repository:
[results](https://github.com/exhuma/quartermaster/blob/main/server/tests/fixtures/eval/RESULTS.md)
and
[baseline](https://github.com/exhuma/quartermaster/blob/main/server/tests/fixtures/eval/BASELINE.md).
