"""Explicit identity migration and operator bootstrap commands."""
import json
import uuid
import click
from flask import current_app
from flask.cli import AppGroup
from app.database.user_migration import connect_database, prepare_migration, apply_migration, normalized_email
from app.services.rbac_policy import ROLE_LABELS

users_cli = AppGroup('users',help='Migrate and administer canonical users.')


@users_cli.command('migrate')
@click.option('--apply',is_flag=True,help='Apply the preflighted migration. Stop app workers first.')
def migrate_users(apply):
    conn = connect_database()
    try:
        plan=prepare_migration(conn,current_app.config.get('ADMIN_EMAILS',()),current_app.config.get('STAFF_EMAILS',()))
        if plan.get('already_applied'):
            click.echo('Unified user migration is already applied.')
            return
        click.echo(json.dumps(dict(source_accounts=plan['source_accounts'],canonical_users=len(plan['users']),
            merged_emails=plan['merged_emails'],archived_orphan_accounts=plan.get('archived_orphan_accounts',0),role_memberships=sum(len(u['roles']) for u in plan['users']),
            mode='apply' if apply else 'dry-run'),indent=2))
        if apply:
            apply_migration(conn,plan)
            click.echo('Migration complete. Original accounts and domain rows are retained in legacy_*_pre_rbac backups.')
            click.echo('Existing sessions and sign-in codes require a new sign-in. Existing jobs now await KYC and job review.')
        else:
            click.echo('No records changed. Stop app workers, take a database backup, then run flask users migrate --apply.')
    except Exception as error:
        raise click.ClickException(str(error)) from error
    finally:
        conn.close()


@users_cli.command('grant')
@click.argument('email')
@click.argument('role',type=click.Choice(list(ROLE_LABELS)))
@click.option('--create',is_flag=True,help='Create an identity if the email is not yet registered.')
def grant_role(email,role,create):
    from app.repository.user_repository import UserRepository
    email=normalized_email(email)
    repository=UserRepository()
    user=repository.find_by_email(email)
    if not user and create:
        conn=repository.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('INSERT INTO users (id,email,first_name) VALUES (%s,%s,%s)',(str(uuid.uuid4()),email,ROLE_LABELS[role]))
            conn.commit()
        finally:
            conn.close()
        user=repository.find_by_email(email)
    if not user:
        raise click.ClickException('Account not found. Use --create to provision a new account.')
    repository.set_roles(user['id'],list(set(user['roles'])|{role}))
    click.echo('Role assigned. The account can sign in through /login using its email.')
