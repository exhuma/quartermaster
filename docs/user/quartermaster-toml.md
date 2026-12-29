# Pins in a repository (`.quartermaster.toml`)

An agent that works in a repository can keep its
[kit version pins](version-pins.md) in the file `.quartermaster.toml`, in the
root of the repository.
The pins are then beside the code that they apply to, and everybody who works
there gets them.

The file is optional.
The agent reads and writes it with its own file tools.
The server never reads or writes it.

The file is not a list of kits to load.
The task still decides which kits an agent gets.

## File format

```toml
# .quartermaster.toml: the kit majors that this repository uses.
schema = 1
project_id = "qm_4f9c2d1e"

[kits]
module-auth-oidc = "v2"
"design/colours" = "v2"
```

`schema`
: The version of the file format.
  The value is `1`.

`project_id`
: Optional.
  A label for the usage figures of the server.
  The agent creates it once and does not change it.
  It has no effect on pins.

`[kits]`
: One major for each pinned kit, in the form `"v<N>"`.
  Only kits with more than one major need an entry.
  Put a full name, such as `design/colours`, in quotes, because it contains a
  slash.

## Use the file

Add this line to your `AGENTS.md`, if your agent does not read the file by
itself:

```text
Read `.quartermaster.toml` and pass its pins to Quartermaster.
```

The agent then does these steps:

1. At the start of a task, it reads the `[kits]` table.
2. It passes the table to the tools:
   `resolve_kits(task="…", pins={…}, project_id="…")` or
   `get_kit(name="…", pin="…")`.
3. If you ask for a version, such as "use module-auth-oidc v1", it writes the
   pin into the file.

[What the user sees](version-pins.md#what-the-user-sees) tells you when the agent
mentions another version.

The prompt `quartermaster_pin_file` has these instructions for the agent.
[Kit version pins](version-pins.md#which-version-the-server-gives) describes how
pins work together with the settings of the server.
