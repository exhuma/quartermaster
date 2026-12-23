# Kits and teams in the web UI

This page is for people who look at kits, change them or decide which ones a
team uses.
Your agents load kits on their own.
You need the web UI only to see or change what they get.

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
Your operator gives you teams and rights at your company's sign-in.
Sign out and in again after a change.

## The Kits page

The list has one group per source: **Only you**, one for each of your teams,
**From other teams** for what your teams subscribe to, and **Company-wide**.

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

Choose *New kit* and pick where it goes under *Add it to*:

- **a team**: for the members of this team;
- **Company-wide**: for everybody, if you are an admin;
- **Only you**: a private kit.

The dialog offers only places that you may change.
A private kit with the name of a company-wide kit replaces that kit, for you
alone.

## Try what an agent gets

The *Kits* page opens with *Which kits does a task need?*
Fill in the two fields and choose *Find kits*:

- **Task**: what the agent is to do;
- **What is the work about?**: the [context](downstream-agent-guidance.md#the-context),
  for example "Planning meals and shopping for a private household".

The result has up to three groups:

- **The agent gets this at once**: the best kit, with its main text.
- **The agent can open these**: other kits that match. The agent sees their
  descriptions and reads them when it needs to.
- **Mandatory**: kits that the agent is always told about.

A line below names what the context left out, for example "Left out because of
the context: 39 kits for software development, 3 of them mandatory."
If you miss a kit, look at its [domains](authoring-kits.md#domains-kits-for-different-fields)
or write a clearer context.

**Offered by other teams, not subscribed** lists kits that fit the task as well,
but that your agents do not get.
If one is useful, [subscribe to it](#kits-from-other-teams).

## The Teams page

The menu shows *Teams* if you are in a team or are an admin.
A team's page has three parts.

### What agents get

The mandatory kits of the team, with those that are mandatory for the whole
company.
An agent is told about a mandatory kit for every task, even if the task does not
match it.
The context still counts: a mandatory kit for software development does not reach
an agent that plans meals.

- *Add mandatory kit* offers all kits the team can see.
- *Remove* takes a kit off the list.
  Kits that are mandatory for the whole company stay.

Choose few.
Every mandatory kit takes space in every answer.

### Kits from other teams

These are the kits of other teams that this team subscribes to.
A subscription counts for all members of the team.
Your agents get the kit when it matches their task, and you can make it
mandatory.

1. Choose *See all offers*, or use the list *Offered by other teams* on the
   *Kits* page.
2. Open the kit and read it: its text goes to all agents of your team.
3. Choose *Subscribe*, and the team if you edit several.

The team that owns the kit can still change it, and you get these changes.
A new major version, such as v2, is different: your team stays with v1 until an
editor chooses *Switch to v2* on the page of the kit.
The team's page tells you when there is one.

*Unsubscribe* ends it at once, and takes the kit off the team's mandatory kits.
If the other team withdraws its offer, your agents lose the kit and the page
says so.

### Kits the team offers

- *Offer a kit* lets other teams subscribe to a kit of this team.
  Everybody who signs in here can then read it, but no agent of another team
  gets it before that team subscribes.
  Other teams cannot change it.
- *Withdraw* ends the offer.
  The teams that subscribe are listed; their agents lose the kit at once.

Only editors in the team can change these lists.
Admins set the kits that are mandatory for everybody on the company-wide
catalog, also on the *Teams* page.
