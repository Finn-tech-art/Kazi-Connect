from django.db import migrations

# Design DB-9 / SR-F-PAY-06: the ledger can only grow. A corrected movement is a new row.
CREATE = """
create or replace function forbid_change() returns trigger language plpgsql as $$
begin
  raise exception '% is append-only', tg_table_name;
end $$;

create trigger ledger_append_only before update or delete on payments_ledgerentry
  for each row execute function forbid_change();
"""

DROP = """
drop trigger if exists ledger_append_only on payments_ledgerentry;
"""


def add_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":  # triggers are written in PostgreSQL's dialect
        # params=None sends the SQL as written. With the default, Django runs it through psycopg's
        # placeholder step, which rejects the PL/pgSQL '%' in the raise message.
        schema_editor.execute(CREATE, params=None)


def drop_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(DROP, params=None)


class Migration(migrations.Migration):

    dependencies = [("payments", "0001_initial")]

    operations = [migrations.RunPython(add_trigger, drop_trigger)]
