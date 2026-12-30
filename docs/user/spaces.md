# Spaces

A space is a group of people who share kits and prompts.
The page *Spaces* of the web UI shows the spaces that you are in.
A space that you are not in does not appear anywhere, and a link to it says that
it does not exist.

Agents get their kits only from spaces, and from what these spaces
[subscribe to](#kits-of-other-spaces).
Somebody who is in no space has no kits.

## What people can do in a space

There are two permissions, and neither includes the other:

- **Gets the kits**: the kits and prompts of the space reach the agents of this
  person.
- **Manages the space**: changes the people, the sources, the runners and the
  settings.

Somebody can manage a space without its kits, for example for another
department.

## Accept an invitation

A manager sends you a link.
It works once, for seven days.

1. Open the link and sign in.
2. Read what the invitation offers.
3. Select *Accept*.

:::{important}
If the invitation offers the kits, accepting it means that **the kits of this
space reach your agents**.
Kits are instructions that your agents follow.
The managers of the space decide what they say, and can change them at any time.
Accept only invitations from people you trust with that.
:::

Everybody in the space sees your name.
To leave, open the space and select *Leave* beside your name.
If a linked role also gives you access, you keep it.

## Create a space

1. Open *Spaces* and select *New space*.
   If the button is missing, your operator limits who can create spaces.
2. Enter a name.
   The short name is part of every address, and you can never change it.
3. Select *Create space*.

You then have both permissions.

## Invite people

1. Open the space and select *Invite somebody*.
2. Choose the permissions.
   The note helps you to recognize the invitation in the list.
3. Copy the link and send it to **one** person.
   The page shows the link only once, and whoever opens it first can use it.

*Withdraw* stops an open invitation.
*Change* and *Remove* beside a member change what this person can do.
You cannot give the kits to a member who does not get them: send this person an
invitation, which adds to what they can already do.
If you remove a manager, the invitations of this manager stop working too.
A space always keeps at least one manager.

## Linked roles

A linked role gives the permissions to everybody who has this role in your
organization.
Nobody is asked, so only an admin who also manages the space can link, change
or unlink a role.
Every manager sees the linked roles.
*Everybody who can sign in* stands for all users.
Your operator can create a space with it, see
[One folder for everybody](../operator/sources.md#one-folder-for-everybody).

## Add a source

A *source* is where the kits and prompts of the space are kept: a git
repository, groups and projects of a GitLab server, or a folder.
You change the kits there, not in Quartermaster.

1. Open the space and select *Add a source*.
2. Select the kind of source, and enter a name and the address.
3. If not everybody can read the source, select an *Access token*:
   - *A token that a runner has* is set up by your operator, who gives you its
     name.
   - *A token that I enter* is stored encrypted.
     Use one that can only read.
4. Select *Add source*.

**Check:** after a short time, the source shows how many files were read, and the
space shows its kits.
Your agents get them with their next call.

The menu *Change* of a source has more:

- *Read now* does not wait for the next time.
- *Settings* changes the address, the token and how often the source is read.
- *Move up* and *Move down* change the order of the sources.
- *Remove* also removes the kits of this source from the space.

The files of a source change all at once: an agent gets either the old or the new
version, never a mixture.

If two sources of a space have a kit or a prompt with the same name, the one of
the first source counts.
The other source shows this as a problem.

### Problems of a source

The source shows what is wrong, with the name of the file:

- If a kit cannot be loaded, agents do not get it.
  The other kits work.
- If a part of `catalog.toml` is not valid, this part has no effect.
- If the whole source cannot be read, the files from the last time stay.

Correct the file in the source and select *Read now*.
[Check the catalog](authoring-kits.md#check-the-catalog) finds most problems
before that.

:::{warning}
Other managers of the space can get a token that you enter, with a runner of
their own.
Do not enter a token that they must not have.
:::

(kits-of-other-spaces)=
## Kits of other spaces

A space can offer kits to all others.
If your space subscribes to them, everybody who gets the kits of your space gets
these kits too.
They keep their full name, such as `design/colours`.

*Offers* in the menu lists what the spaces offer.
Everybody can read these kits, but agents get them only from a subscription.

### Subscribe

You must manage the space that gets the kits.

1. Open *Offers* and read the kits.
   Their text goes to the agents of everybody in your space.
2. Select *Subscribe*, and select your space if you manage more than one.
3. Select what to take:
   - *Everything … offers, now and later* also takes the kits that the other
     space offers in the future.
   - *Only these kits* takes the ones that you select.
4. Look at the kits marked *Mandatory*.
   Your agents get their descriptions for every task, because the other space
   decided so.
5. Select *Subscribe*.

**Check:** the *Kits* page lists the kits, and *Subscriptions* on the page of
your space shows the other space.

:::{important}
The managers of the other space decide what these kits say, and can change them
at any time.
Subscribe only to spaces that you trust with that.
:::

You get nothing else of the other space: no other kits, no prompts, and not who
is in it.
Its managers see the name of your space.

*Change* on the page of your space selects other kits, and *Unsubscribe* ends
the subscription at once.
Everybody in the space sees the subscriptions, but only managers change them.

(hold-a-version)=
### Hold a version

A kit follows its new major versions, such as `v2`, by itself.
If you want to decide when your space changes to a new one, select *Hold v1*
instead of *Newest version* beside the kit.

- Everybody in the space then gets `v1` only.
  A [version pin](version-pins.md) cannot select another version.
- Changes that the other space makes in `v1` still arrive.
- Somebody who also gets the kit in another way, for example from the other
  space itself, has those versions too.

### When a kit stops arriving

The other space can end an offer, delete a held version, or be deleted.
Agents then do not get the kit any more, and nothing replaces it.
*Subscriptions* on the page of your space says which kit is missing and why.
If the kit comes back, your agents get it again.

### Offer kits

[Offer kits to other spaces](authoring-kits.md#offer-kits-to-other-spaces) tells
you how.
*Offered to other spaces* on the page of the space shows its managers what it
offers and which spaces subscribe.
You cannot offer the kits that your space gets from others.

## Runners

A *runner* is the program that reads the sources.
Usually you need nothing here: the server has a shared runner.
Add your own if the shared runner cannot reach a source:

1. Select *New runner* and enter a name.
2. Copy the command and run it on a machine that reaches the source and
   Quartermaster.
   The page shows the token only once.

**Check:** the runner is shown as online.

Your own runner needs a [configuration](../operator/sources.md#the-built-in-runner)
for folders and access tokens.
If shared runners must not read the sources of the space, turn them off in the
*Settings* of the space.

## For admins

- **Being an admin gives you no access** to a space.
  You do not see spaces that you are not in.
- *Spaces without a manager* lists the spaces whose managers have not signed in
  for a while.
  Select *Appoint* and enter the user id of the new manager.
  Everybody finds their own user id in the menu with their name.
  The new manager does not get the kits.
- *Shared runners* lists the runners that work for all spaces that accept them.
  [Sources and runners](../operator/sources.md) describes how to set them up.
