"""Passwords on users, roles and user_roles, profile phone

Moves email + password credentials from password_credentials into the users table (keeping
every existing hash, failed-attempt count and lock), adds roles ("user", "admin") with every
existing account given "user", and adds phone + updated_at to profiles.

Revision ID: 0009
Revises: 0008
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ---- passwords move onto users ----
    op.add_column("users", sa.Column("password_hash", sa.String(255), nullable=True))
    op.add_column("users", sa.Column("password_changed_at", sa.DateTime(timezone=True),
                                     nullable=True))
    op.add_column("users", sa.Column("failed_login_attempts", sa.Integer(), nullable=False,
                                     server_default=sa.text("0")))
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    op.execute("""
        UPDATE users u
           SET password_hash = c.password_hash,
               password_changed_at = c.updated_at,
               failed_login_attempts = c.failed_attempts,
               locked_until = c.locked_until
          FROM password_credentials c
         WHERE c.user_id = u.id
    """)
    op.drop_table("password_credentials")

    # ---- roles ----
    roles = op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("name", name=op.f("uq_roles_name")),
    )
    op.bulk_insert(roles, [
        {"id": 1, "name": "user", "description": "Every account. Uses the assistant."},
        {"id": 2, "name": "admin", "description": "Manages users and roles."},
    ])
    op.execute("SELECT setval(pg_get_serial_sequence('roles', 'id'), 2)")
    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("granted_by", sa.Uuid(), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"],
                                name=op.f("fk_user_roles_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"],
                                name=op.f("fk_user_roles_role_id_roles"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["granted_by"], ["users.id"],
                                name=op.f("fk_user_roles_granted_by_users"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("user_id", "role_id", name=op.f("pk_user_roles")),
    )
    op.execute("INSERT INTO user_roles (user_id, role_id, granted_at) "
               "SELECT id, 1, now() FROM users")

    # ---- profile ----
    op.add_column("profiles", sa.Column("phone", sa.String(20), nullable=True))
    op.add_column("profiles", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("profiles", "updated_at")
    op.drop_column("profiles", "phone")
    op.drop_table("user_roles")
    op.drop_table("roles")
    op.create_table(
        "password_credentials",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"],
                                name=op.f("fk_password_credentials_user_id_users"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_password_credentials")),
    )
    op.execute("""
        INSERT INTO password_credentials (user_id, password_hash, failed_attempts,
                                          locked_until, updated_at)
        SELECT id, password_hash, failed_login_attempts, locked_until,
               coalesce(password_changed_at, now())
          FROM users WHERE password_hash IS NOT NULL
    """)
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_attempts")
    op.drop_column("users", "password_changed_at")
    op.drop_column("users", "password_hash")
