# Kits in the web UI

Your agents load kits without the web UI.
You need it to see what they get, and to find out why.

You see the kits and prompts of the [spaces](spaces.md) that you *get the kits*
of, and your agents get the same ones.
These include the kits that your spaces
[subscribe to](spaces.md#kits-of-other-spaces).
A kit of any other space appears only under *Offers*, if its space offers it.
Without an offer, a link to it says that it does not exist.

The web UI does not change kits.
[Authoring kits](authoring-kits.md) tells you where they are kept.

## The Kits page

The list has one group for each space.
If you are in no space, or if your spaces have no kits, the page tells you what
to do.

The search field above the list also finds sections of kits.
A kit in red shows *Cannot be loaded*, with the reason.
Agents do not get it until somebody repairs it.

Select a kit to read it.
Below its description, one line says which work it is for:

- "Made for software development. Agents get it unless their context is about
  other work."
- "Fits every kind of work."

The author of the kit sets this with
[domains](authoring-kits.md#domains-kits-for-different-fields), and the server
compares them with the [context](downstream-agent-guidance.md#the-context) that
an agent passes.

The next line names the space, and says whether the kit is mandatory there.
For a kit of another space, it also names which of your spaces subscribe, and
the version if one holds it.

(names-of-kits)=
### Names of kits

Two spaces may have a kit of the same name.
`space/name`, such as `design/colours`, always means the kit of that space.
The plain name `colours` works for your agents as long as only one of your
spaces has a kit with this name.
Otherwise the server answers with the full names to choose from.

The page of a kit says so if agents need the full name.
Agents, the addresses of [skills](skills.md) and [version pins](version-pins.md)
accept both forms, and prompts have the same rule.

### Read a kit

The sections of a kit are on the left.
If the kit has more than one major version, select one beside the name.

- *More → Versions and changes* shows the changelog and compares two majors.
- *More → When agents get it* shows the tools that an agent needs for the kit.

## Try what an agent gets

The *Kits* page opens with *Which kits does a task need?*
Fill in the two fields, then select *Find kits*:

- **Task**: what the agent must do;
- **What is the work about?**: the [context](downstream-agent-guidance.md#the-context),
  for example "Planning meals and shopping for a private household".

The result has up to three groups of kits:

- **The agent gets this at once**: the best kit, with its main text.
- **The agent can open these**: other kits that match. The agent sees their
  descriptions and reads them when it needs to.
- **Mandatory**: kits that the agent always gets as a description.

:::{figure} /_static/img/kit-finder.png
:alt: The kit finder with the task Plan the catering for 80 guests with several diets. The agent gets event-catering at once and can open five other kits. The last line says that 6 kits for software development were left out, 1 of them mandatory.
:width: 100%

The kits for a catering task.
The last line names the kits that the context left out.
:::

A line below the groups names what the context left out, for example "Left out
because of the context: 6 kits for software development, 1 of them mandatory."
If the context is near a field but does not clearly belong to it, the line says
so.
The agent then decides whether the kits of that field apply.

If you miss a kit, look at its [domains](authoring-kits.md#domains-kits-for-different-fields)
or write a clearer context.

## The Offers page

It lists the kits that spaces [offer to others](spaces.md#kits-of-other-spaces),
with a search.
Select a kit to read it, before your space subscribes.
The page says if your agents get the kit already.
If you manage a space, *Subscribe* gives the kit to its people.

## The page of a space

*Spaces* → the name of the space shows its kits and prompts.
Mandatory kits are marked, and a kit that cannot be loaded is red.

An agent gets the description of a mandatory kit for every task, even if the
task does not match it.
The context still counts.
A mandatory kit for software development does not reach an agent that plans
meals.
[Mandatory kits](authoring-kits.md#mandatory-kits) are listed in the source of
the space.

*Subscriptions* shows the kits of other spaces, and *Offered to other spaces*
shows managers who takes the kits of this one.

:::{figure} /_static/img/space-page.png
:alt: The page of the space Design. It lists three kits, one of them mandatory, one prompt, a subscription to a kit of the space Events, the source Design kits with the number of files, the kit that the space offers, and the members.
:width: 100%

The page of the space *Design* for somebody who manages it.
:::
