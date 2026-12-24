# Quartermaster documentation

**Quartermaster** is a self-hosted [MCP](https://modelcontextprotocol.io) server
for AI instruction kits, with a web UI.
A kit is a set of versioned rules for one topic.
Your coding agent describes its task, and the server returns the kits that
apply.
The files of a kit never become part of your project.

Select the section for your work:

- **[Users](user/index.md)**: connect an agent to a server, or write kits and
  prompts.
- **[Operators](operator/index.md)**: run a server for your team or company.
- **[Developers](developer/index.md)**: change the source code of Quartermaster.

The [Changelog](changelog.md) lists the changes in each release.
[Upgrading](upgrading.md) tells you what to do when you install a newer release.

```{toctree}
:hidden:
:maxdepth: 2

user/index
operator/index
developer/index
upgrading
changelog
```
