"""
Alembic environment of the application's own tables.

``app.database`` hands over the connection. Nothing here comes from the
application, so the migrations keep working while it changes.
"""

from alembic import context

context.configure(
    connection=context.config.attributes["connection"],
    version_table="quartermaster_version",
)
with context.begin_transaction():
    context.run_migrations()
