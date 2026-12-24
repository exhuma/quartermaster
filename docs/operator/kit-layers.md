# Kit layers

Quartermaster can serve kits from several folders.
Each folder is a **layer** with a name.
Use layers when a company-wide catalog and the additions of a site live in
different places, or when teams have [kits of their own](teams.md).
For one folder, set `QM_KITS_ROOT` and skip this page.

The [prompts catalog](../user/prompts-catalog.md) uses the same file format,
under `QM_PROMPT_LAYERS_FILE`.

## The layers file

Set `QM_KIT_LAYERS_FILE` to the path of a TOML file.
It takes precedence over `QM_KITS_ROOT`.
Relative paths start at the folder of the file.

```toml
# /data/layers.toml: the first layer is the base, later ones go on top

[[layer]]
name = "company"
path = "company-kits"          # /data/company-kits
readonly = true                # nobody changes it through this server

[[layer]]
name = "synced"
path = "synced-kits"
readonly_webdav = true         # changes in the web UI and API only

[[layer]]
name = "site"
path = "site-kits"
```

`name`
: Required.
  Part of web addresses, such as `/dav/company/`.
  Use lowercase letters, digits and hyphens.
  Every name must be unique.

`path`
: Required.
  The folder with the kits.

`readonly`
: Optional, default `false`.
  Forbids changes through the web UI, the API and WebDAV.

`readonly_rest`, `readonly_webdav`
: Optional, default the value of `readonly`.
  The same for one of the two ways only.
  `readonly_rest` covers the web UI and the API.

`role`, `title`, `source_url`
: Optional, only for kits.
  They make the layer the catalog of a team.
  See [Declare a team](teams.md#declare-a-team).

The file is read at startup, so restart after a change.
Startup stops with a message when:

- the file is invalid;
- a name occurs twice;
- every layer is `readonly`;
- the folder of a team overlaps the folder of another layer;
- the folder of a layer and `QM_PRIVATE_KITS_ROOT` overlap: whoever may open the
  layer could read the private kits.

```bash
docker run -d --name quartermaster -p 8000:8000 \
  -e QM_OIDC_ISSUER=https://auth.example.com/realms/company \
  -e QM_OIDC_AUDIENCE=quartermaster \
  -e QM_RESOURCE_BASE_URL=https://qm.example.com \
  -e QM_KIT_LAYERS_FILE=/data/layers.toml \
  -v qm-data:/data \
  -v /srv/company-kits:/data/company-kits \
  -v /srv/synced-kits:/data/synced-kits \
  -v /srv/site-kits:/data/site-kits \
  ghcr.io/exhuma/quartermaster:stable
```

**Check:** the *Kits* page of the web UI lists the kits of all layers.

## Which layer a kit comes from

These rules apply to the layers without a `role`, the company-wide ones.
The kits of a team are never mixed with those of another layer.

- A kit that exists in one layer is served from there.
- A kit that exists in several layers is served from the last one, with all
  its versions.
  The copies below are hidden.
- Sections of a hidden copy that are marked `binding = true` stay: see below.

```mermaid
flowchart TB
  subgraph stack [Layers, first to last]
    direction TB
    company["company (base)<br/>owns kit-A, kit-B<br/>kit-B has a binding section"]
    site["site (on top)<br/>owns kit-B"]
    company -->|later layer wins| site
  end

  site ==>|"kit-B from the last layer"| served([Served kit-B])
  company -.->|"binding section added"| served
  company ==>|"kit-A: only here"| servedA([Served kit-A])

  classDef base fill:#0072B2,color:#fff,stroke:#000;
  classDef overlay fill:#E69F00,color:#000,stroke:#000;
  classDef result fill:#009E73,color:#fff,stroke:#000;
  class company base
  class site overlay
  class served,servedA result
```

A new kit that names no layer goes into the last company-wide layer that can
be changed.

### Binding sections

A lower layer can keep a section in force when a layer above replaces the kit.
Mark the section in the kit's `index.toml`:

```toml
[[sections]]
file = "policy.md"
title = "Company security policy"
gloss = "Security rules that apply to every site"
always_load = true
binding = true
```

- The section is served in front of the sections of the upper layer.
- A section with the same file name in the upper layer does not replace it.
- Text, title and flags come from the layer that declares the section.

The flag does not protect the file.
Whoever may change the lower layer can still edit or remove the section.
To forbid that, set the layer to `readonly`.
With a single layer the flag has no effect.

Use it for rules that must not be bypassed, such as security or compliance.

## Addresses of a layer

| Address | What it is |
| --- | --- |
| `/dav/<layer>/` | The layer as a network drive. |
| `/api/kits/layers` | The layers the caller may see. |
| `/api/kits/layers/<layer>` | The kits of one layer, unmerged. |

[Roles and teams](teams.md#webdav) describes who may open and change them.

## Going back to one folder

Unset `QM_KIT_LAYERS_FILE`, set `QM_KITS_ROOT` and restart.
No kit files are changed.
The network drive is at `/dav/` again.
