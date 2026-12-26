# Releasing

A release starts with a version tag.
When you push the tag, GitHub Actions builds the image and publishes it as
`ghcr.io/exhuma/quartermaster`.

Versions are calendar versions with an optional suffix:
`vYYYY.M.D`, or `vYYYY.M.D-alpha.N`, `vYYYY.M.D-beta.N` or `vYYYY.M.D-rc.N`.
Month and day have no zero in front.

## Prepare the release

The changelog gets its version in a pull request, before the tag.
The examples use version `2026.6.25-beta.1`.

1. Create a branch from `main`:

   ```bash
   git switch -c chore/release-2026-6-25-beta-1 origin/main
   ```

2. In `changelog.in`, replace `unreleased` with the version in each new line.
   Write the version in the Python form:

   | Tag | Version in `changelog.in` |
   | --- | --- |
   | `v2026.6.25-alpha.1` | `2026.6.25a1` |
   | `v2026.6.25-beta.1` | `2026.6.25b1` |
   | `v2026.6.25-rc.1` | `2026.6.25rc1` |
   | `v2026.6.25` | `2026.6.25` |

3. Put these lines below a comment for the date, as for the other releases.
4. In `changelog-releases.yaml`, add an entry for the date.
   It needs `date` and `notes`.
   All releases of one date share the entry, so add a paragraph for a second
   one:

   ```yaml
   "2026.6.25":
     date: 2026-06-25
     notes: >
       What the release brings, and whether operators must do something.
   ```

5. If the release needs steps from operators, catalog maintainers or agents, add
   a section to [Upgrading](../upgrading.md).
6. Create `CHANGELOG.md` and the changelog of the web UI:

   ```bash
   task changelog
   ```

7. Make sure that the changelog contains the release.
   The command must end with status 0.
   Use the version without the suffix:

   ```bash
   uv run --project server clproc changelog.in check 2026.6.25
   ```

8. Commit all changed files, open a pull request and wait for the check *Tests*.
9. Merge the pull request with a merge commit.

## Publish the release

:::{warning}
Push a tag only when everything is ready.
The push is the publication, and people can pull the image a few minutes later.
:::

1. Get the merged `main`:

   ```bash
   git switch main
   git pull
   ```

2. Tag the merge commit and push the tag:

   ```bash
   git tag -a v2026.6.25-beta.1 -m "Quartermaster v2026.6.25-beta.1"
   git push origin v2026.6.25-beta.1
   ```

3. Wait for the workflow
   [Build & Push MCP server image](https://github.com/exhuma/quartermaster/actions/workflows/build-push.yml).
   It runs all tests before it builds the image.
4. Pull the image to check it:

   ```bash
   docker pull ghcr.io/exhuma/quartermaster:2026.6.25-beta.1
   ```

If the workflow fails before the image is published, correct the problem on
`main` and release the next number.
Do not move a tag that you pushed.

## Image tags

Each release publishes two kinds of image tags:

- **The full version**, for example `:2026.6.25-beta.1`.
  It always names the same image.
- **One or more channels.**
  A channel moves to the newest release that is at least as mature as its name.

[`scripts/derive_channels.sh`](https://github.com/exhuma/quartermaster/blob/main/scripts/derive_channels.sh)
decides which channels move:

| Release | Channels that move |
| --- | --- |
| `vYYYY.M.D-alpha.N` | `alpha` |
| `vYYYY.M.D-beta.N` | `beta`, `alpha` |
| `vYYYY.M.D-rc.N` | `rc` |
| `vYYYY.M.D` | `stable`, `beta`, `alpha` |

- A release candidate moves only `rc`.
  Testers who follow `beta` or `alpha` do not get it.
- A channel exists from its first release on.
  Without a final release, there is no `stable`.
- No release moves `latest`.
  Do not use that tag.

The image also contains the name of its most mature channel.
The documentation in the image uses this name in its Docker examples.

## Builds without a release

- **Pull requests to `main`** run the workflow *Tests*: the backend checks,
  the web UI checks and the documentation build.
- **Pushes to `main`** run the same tests and build the image, but do not
  publish it.
