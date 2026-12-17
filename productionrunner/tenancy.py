"""Local account provisioning and explicit, backed-up migration of the original MVP."""
import re
from contextlib import contextmanager
import sqlite3
from pathlib import Path

import click
from werkzeug.security import generate_password_hash


ROLES = {'planner', 'operator', 'inspector', 'admin', 'viewer', 'display', 'management'}


def validate_roles(value):
    assigned = set(value.split(','))
    if not assigned or not assigned <= ROLES or ('display' in assigned and len(assigned)>1):
        raise click.ClickException('Unknown role.')
    return ','.join(sorted(assigned))


def validate_tenant(slug, name):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', slug) or not name.strip():
        raise click.ClickException('Use a lowercase organization slug and a nonempty name.')


@contextmanager
def connect(app):
    from .database import connect as open_database
    connection = open_database(app.config['DATABASE'])
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def register_commands(app):
    schema = Path(app.root_path, 'schema.sql').read_text()

    @app.cli.command('init-db')
    def init_db():
        """Initialize a fresh database; never implicitly assign legacy data."""
        from .database import is_postgres, migrate
        if is_postgres(app.config['DATABASE']):
            migrate(app.config['DATABASE'])
            click.echo('PostgreSQL migrations applied.')
            return
        with connect(app) as conn:
            columns = {r[1] for r in conn.execute('PRAGMA table_info(tickets)')}
            if columns and 'tenant_id' not in columns:
                raise click.ClickException('Legacy database: stop the app and run migrate-tenancy with an explicit organization and backup path.')
            migrate_template_source(conn)
            migrate_shipping_methods(conn)
            migrate_station_messages(conn,schema)
            conn.executescript(schema)
            # Existing SQLite installs retain embedded bytes. Remote storage is PostgreSQL-only.
            for table in ('part_revisions', 'part_dxf'):
                names = {r[1] for r in conn.execute('PRAGMA table_info('+table+')')}
                for name, kind in [('object_key','TEXT'), ('object_size','INTEGER')]:
                    if name not in names:
                        conn.execute('ALTER TABLE '+table+' ADD COLUMN '+name+' '+kind)
            if 'owner_id' not in {r[1] for r in conn.execute('PRAGMA table_info(job_threads)')}:
                conn.execute('ALTER TABLE job_threads ADD COLUMN owner_id INTEGER REFERENCES users(id)')
        click.echo('Database initialized (existing data preserved).')

    @app.cli.command('add-tenant')
    @click.argument('slug')
    @click.option('--name', required=True)
    def add_tenant(slug, name):
        validate_tenant(slug, name)
        try:
            with connect(app) as conn:
                conn.execute('INSERT INTO tenants(slug,name) VALUES(?,?)', (slug, name.strip()))
        except sqlite3.IntegrityError:
            raise click.ClickException('Organization already exists.') from None
        click.echo(f'Created organization {slug}.')

    @app.cli.command('add-user')
    @click.argument('username')
    @click.option('--tenant', required=True)
    @click.option('--roles', required=True)
    @click.password_option()
    def add_user(username, tenant, roles, password):
        """Create an individual identity with one organization membership."""
        roles = validate_roles(roles)
        if not username.strip() or len(password) < 12:
            raise click.ClickException('Use a nonempty username and at least 12 password characters.')
        try:
            with connect(app) as conn:
                organization = conn.execute('SELECT id FROM tenants WHERE slug=?', (tenant,)).fetchone()
                if not organization:
                    raise click.ClickException('Unknown organization.')
                user = conn.execute('INSERT INTO users(username,password_hash) VALUES(?,?)',
                                    (username.strip(), generate_password_hash(password)))
                conn.execute('INSERT INTO memberships VALUES(?,?,?)', (organization[0], user.lastrowid, roles))
        except sqlite3.IntegrityError:
            raise click.ClickException('Username already exists; use set-membership for an existing identity.') from None
        click.echo(f'Created {username} in {tenant}.')

    @app.cli.command('set-membership')
    @click.argument('username')
    @click.option('--tenant', required=True)
    @click.option('--roles', help='Comma-separated roles; replaces this organization membership only.')
    @click.option('--revoke', is_flag=True, help='Disable access while preserving historical attribution.')
    def set_membership(username, tenant, roles, revoke):
        if revoke == (roles is not None):
            raise click.ClickException('Choose exactly one of --roles or --revoke.')
        assigned = '' if revoke else validate_roles(roles)
        with connect(app) as conn:
            conn.execute('BEGIN IMMEDIATE')
            user = conn.execute('SELECT id FROM users WHERE username=?', (username,)).fetchone()
            organization = conn.execute('SELECT id FROM tenants WHERE slug=?', (tenant,)).fetchone()
            if not user or not organization:
                raise click.ClickException('Unknown user or organization.')
            from .admin import bump, protects_last_admin, deleted_member
            if deleted_member(conn, organization[0], user[0]):
                raise click.ClickException('This organization account was permanently deleted and cannot be restored.')
            if protects_last_admin(conn, organization[0], user[0], assigned):
                raise click.ClickException('Keep at least one active admin. Assign another admin first.')
            conn.execute('INSERT INTO memberships VALUES(?,?,?) ON CONFLICT(tenant_id,user_id) DO UPDATE SET roles=excluded.roles',
                         (organization[0], user[0], assigned))
            bump(conn, organization[0], user[0], invalidate=True)
            from .pin_auth import audit
            import getpass
            import time
            audit(conn, organization[0], user[0], 'membership_changed', 'local-os:' + getpass.getuser(), time.time(),
                  'CLI membership set to: ' + (assigned or 'inactive'))
        click.echo(f'Updated membership for {username} in {tenant}.')

    @app.cli.command('migrate-tenancy')
    @click.option('--tenant', required=True)
    @click.option('--name', required=True)
    @click.option('--backup', required=True, type=click.Path(path_type=Path))
    def migrate_tenancy(tenant, name, backup):
        """OFFLINE ONLY: assign every legacy record to one named organization."""
        validate_tenant(tenant, name)
        with connect(app) as conn:
            columns = {r[1] for r in conn.execute('PRAGMA table_info(tickets)')}
            if not columns or 'tenant_id' in columns:
                raise click.ClickException('Migration requires the original single-tenant schema; no changes made.')
            # Exclusive creation prevents overwriting either the source or an earlier backup.
            try:
                with backup.open('xb'):
                    pass
            except FileExistsError:
                raise click.ClickException('Backup path already exists; choose a new path.') from None
            backup.chmod(0o600)
            with sqlite3.connect(backup) as destination:
                conn.backup(destination)
            conn.execute('PRAGMA foreign_keys=OFF')
            tables = ('users', 'tickets', 'operations', 'inspections', 'events')
            prefix = 'BEGIN EXCLUSIVE;\nDROP TRIGGER events_no_update;\nDROP TRIGGER events_no_delete;\n'
            prefix += '\n'.join(f'ALTER TABLE {table} RENAME TO legacy_{table};' for table in tables)
            try:
                # executescript starts the transaction; all DDL and copies roll back together.
                conn.executescript(prefix + '\n' + schema)
                conn.execute('INSERT INTO tenants(id,slug,name) VALUES(1,?,?)', (tenant, name.strip()))
                conn.execute('INSERT INTO users SELECT id,username,password_hash FROM legacy_users')
                conn.execute('INSERT INTO memberships SELECT 1,id,roles FROM legacy_users')
                for table in tables[1:]:
                    fields = [row[1] for row in conn.execute(f'PRAGMA table_info(legacy_{table})')]
                    names = ','.join(fields)
                    conn.execute(f'INSERT INTO {table}({names},tenant_id) SELECT {names},1 FROM legacy_{table}')
                for table in reversed(tables):
                    conn.execute(f'DROP TABLE legacy_{table}')
                if conn.execute('PRAGMA foreign_key_check').fetchall():
                    raise click.ClickException('Ownership validation failed; migration rolled back. Backup retained.')
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.execute('PRAGMA foreign_keys=ON')
        click.echo(f'Migrated all legacy records to {tenant}. Backup: {backup}')


def migrate_template_source(conn):
    """SQLite equivalent of DROP NOT NULL; keep ids, foreign keys and audit triggers."""
    columns=conn.execute('PRAGMA table_info(part_plan_templates)').fetchall()
    if not any(r[1]=='source_request_id' and r[3] for r in columns):return
    definition=conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='part_plan_templates'").fetchone()[0]
    objects=[r[0] for r in conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='part_plan_templates' AND type IN ('trigger','index') AND sql IS NOT NULL")]
    conn.commit();conn.execute('PRAGMA foreign_keys=OFF');conn.execute('PRAGMA legacy_alter_table=ON')
    try:
        conn.execute('BEGIN IMMEDIATE')
        definition=re.sub(r'(?i)source_request_id\s+TEXT\s+NOT NULL','source_request_id TEXT',definition)
        definition=definition.replace('part_plan_templates','part_plan_templates_new',1)
        conn.execute(definition)
        conn.execute('INSERT INTO part_plan_templates_new SELECT * FROM part_plan_templates')
        conn.execute('DROP TABLE part_plan_templates')
        conn.execute('ALTER TABLE part_plan_templates_new RENAME TO part_plan_templates')
        for sql in objects:conn.execute(sql)
        if conn.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Template migration foreign-key check failed')
        conn.commit()
    except Exception:
        conn.rollback();raise
    finally:
        conn.execute('PRAGMA legacy_alter_table=OFF');conn.execute('PRAGMA foreign_keys=ON')


def migrate_shipping_methods(conn):
    """Expand transport choices without rewriting existing shipments or foreign keys."""
    for table in ('shipping_rules','shipping_plans','shipping_loads'):
        row=conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone()
        if not row or "method IN ('fedex','ltl')" not in row[0]:continue
        objects=[r[0] for r in conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('trigger','index') AND sql IS NOT NULL",(table,))]
        sequence=conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?',(table,)).fetchone()
        conn.commit();conn.execute('PRAGMA foreign_keys=OFF');conn.execute('PRAGMA legacy_alter_table=ON')
        try:
            conn.execute('BEGIN IMMEDIATE')
            definition=row[0].replace(table,table+'_new',1).replace("method IN ('fedex','ltl')","method IN ('parcel','fedex','ltl')")
            conn.execute(definition);conn.execute(f'INSERT INTO {table}_new SELECT * FROM {table}')
            conn.execute(f'DROP TABLE {table}');conn.execute(f'ALTER TABLE {table}_new RENAME TO {table}')
            for sql in objects:conn.execute(sql)
            if sequence:conn.execute('UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name=?',(sequence[0],table))
            if conn.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Shipping migration foreign-key check failed')
            conn.commit()
        except Exception:
            conn.rollback();raise
        finally:
            conn.execute('PRAGMA legacy_alter_table=OFF');conn.execute('PRAGMA foreign_keys=ON')


def migrate_station_messages(conn,schema):
    columns=conn.execute('PRAGMA table_info(job_threads)').fetchall()
    if not any(r[1]=='ticket_id' and r[3] for r in columns):return
    tables=('job_threads','job_messages','job_message_reads')
    conn.commit();conn.execute('PRAGMA foreign_keys=OFF');conn.execute('PRAGMA legacy_alter_table=ON')
    try:
        conn.execute('BEGIN IMMEDIATE')
        for table in tables:
            start=schema.index('CREATE TABLE IF NOT EXISTS '+table+' (')
            definition=schema[start:schema.index(');',start)+2].replace(table,table+'_new',1)
            objects=[r[0] for r in conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('trigger','index') AND sql IS NOT NULL",(table,))]
            names=','.join(r[1] for r in conn.execute('PRAGMA table_info('+table+')'))
            conn.execute(definition);conn.execute(f'INSERT INTO {table}_new({names}) SELECT {names} FROM {table}')
            conn.execute('DROP TABLE '+table);conn.execute(f'ALTER TABLE {table}_new RENAME TO {table}')
            for sql in objects:conn.execute(sql)
        if conn.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Message migration foreign-key check failed')
        conn.commit()
    except Exception:
        conn.rollback();raise
    finally:
        conn.execute('PRAGMA legacy_alter_table=OFF');conn.execute('PRAGMA foreign_keys=ON')
