# Kits and teams in the web UI

This page is for people who look at kits, change them or decide which ones a
team uses.
Your agents load kits without the web UI.
You need it only to see or change what they get.

## What you see

| Kind of kit | Who sees it | Who changes it |
| --- | --- | --- |
| Company-wide | Everybody | Admins |
| Team | Members of the team | Editors in the team |
| Offered by a team | Everybody, in the web UI only | Editors in the team that owns it |
| Subscribed to | Members of the team that subscribes | Editors in the team that owns it |
| Private | Only you | You |

A kit that you may not see does not appear anywhere, and a link to it says that
it does not exist.
Your operator gives you your teams and rights at the identity provider.
If they change, sign out and sign in again.

## The Kits page

The list has one group for each source:

- **Only you**: your private kits;
- one group for each of your teams;
- **From other teams**: the kits that your teams subscribe to;
- **Company-wide**: the kits for everybody.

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

The next line says where the kit comes from, for example:

- "From Design. Offered to other teams: 2 teams subscribe. Not mandatory."
- "From Programming. Subscribed by Design (v1). Mandatory for Design."
- "Offered by Programming. Your agents get it only when your team subscribes."

If a team keeps its kits in git, the page names the repository.
Change the kit there.

### Names of kits

Two teams may have a kit of the same name.
`team/name`, such as `design/colours`, always means the kit of that team.
The plain name `colours` means the first of these that exists: your private
kit, the company-wide kit, a kit of one of your teams, a kit one of them
subscribes to.
The list shows the name that works for you.
Agents, links and [version pins](version-pins.md) accept both forms.

### Create a kit

Select *New* above the list.
Enter a name and a summary, and select a place under *Add it to*:

- **a team**: for the members of this team;
- **Company-wide**: for everybody, if you are an admin;
- **Only you**: a private kit.

The dialog offers only places that you may change.
A private kit with the name of a company-wide kit replaces that kit, for you
alone.

[Authoring kits](authoring-kits.md#write-a-kit-in-the-web-ui) has all steps, from
the first text to the check.

### Read, change or delete a kit

The sections of a kit are on the left.
If the kit has more than one major version, select one beside the name.

- *Edit section* and *Add section* change the text.
- *More → Versions and changes* shows the changelog and compares two majors.
- *More → When agents get it* shows the tools that an agent needs for the kit.
- *More → Delete kit* removes the kit with all its versions.
  You cannot undo this.

If you may not change a kit, the page shows *read-only* beside its name.
Point at the question mark to see the reason.
Private kits have no *Versions and changes* and no *When agents get it*.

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

**Offered by other teams, not subscribed** lists more kits that match the task.
Your agents do not get these kits.
If one is useful, [subscribe to it](#kits-from-other-teams).

## The Teams page

The menu shows *Teams* if you are in a team or are an admin.
If you are in one team only, *Teams* opens the page of that team.
The page has three parts.

:::{figure} /_static/img/team-page.png
:alt: The page of the team Design. What agents get lists three mandatory kits and 9 other kits. Kits from other teams lists programming/accessibility v1. Kits Design offers lists ux-principles, which Programming subscribes to.
:width: 100%

The page of the team *Design*.
:::

### What agents get

This part lists the mandatory kits of the team and those of the whole company.
An agent gets the description of a mandatory kit for every task, even if the
task does not match it.
The context still counts.
A mandatory kit for software development does not reach an agent that plans
meals.

- *Add mandatory kit* offers all kits that the team can see.
- *Remove* makes a kit optional again.
  Kits that are mandatory for the whole company stay.

Keep the list short.
Each mandatory kit makes every response longer.

### Kits from other teams

These are the kits of other teams that this team subscribes to.
A subscription is for all members of the team.
Your agents get the kit if it matches their task.
You can also make it mandatory.

1. Select *See all offers*, or use the list *Offered by other teams* on the
   *Kits* page.
2. Open the kit and read it, because its text goes to all agents of your team.
3. Select *Subscribe*.
   If you are an editor in more than one team, select the team too.

The team that owns the kit can still change it, and you get these changes.
You do not get a new major version, such as v2, automatically.
The page of the team tells you that v2 exists.
Your team stays on v1 until an editor selects *Switch to v2* on the page of the
kit.

*Unsubscribe* ends the subscription immediately.
The kit is then also not mandatory for the team.
If the other team withdraws its offer, your agents lose the kit, and the page
says so.

### Kits the team offers

- *Offer a kit* lets other teams subscribe to a kit of this team.
  All users can then read it in the web UI, but cannot change it.
  Agents of another team get it only after that team subscribes.
- *Withdraw* ends the offer.
  The web UI first lists the teams that subscribe.
  Their agents lose the kit immediately.

Only editors in the team can change these lists.
Admins select the kits that are mandatory for everybody.
They do this on the *Teams* page too, at the company-wide catalog.
