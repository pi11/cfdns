"""Store LiveInternet credentials and successful domain registrations."""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("app_settings", sa.Column("liveinternet_email", sa.String(length=320)))
    op.add_column("app_settings", sa.Column("encrypted_liveinternet_password", sa.Text()))
    op.add_column("app_settings", sa.Column("encrypted_anticaptcha_key", sa.Text()))
    op.create_table(
        "liveinternet_registrations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hostname", sa.String(length=253), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index(
        "ix_liveinternet_registrations_hostname",
        "liveinternet_registrations",
        ["hostname"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("liveinternet_registrations")
    op.drop_column("app_settings", "encrypted_anticaptcha_key")
    op.drop_column("app_settings", "encrypted_liveinternet_password")
    op.drop_column("app_settings", "liveinternet_email")
