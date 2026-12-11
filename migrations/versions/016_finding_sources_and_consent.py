"""Restore case-scoped finding citations and reassess unposted payment consent."""
from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "016_finding_sources_and_consent"
down_revision = "015_recheck_transfer_receiving"


def upgrade():
    db = op.get_bind()
    # Source IDs exclude '@'. Split the stored citation so SQLite can seek the
    # full (workspace, account, source, version) primary key on large histories.
    db.exec_driver_sql("""INSERT OR IGNORE INTO evidence_link (w,a,complaint,source,version)
        SELECT f.w,f.a,f.complaint,v.id,v.version
        FROM delivery_finding f CROSS JOIN json_each(f.body,'$.sources') AS ref
        JOIN source_version v ON (v.w,v.a)=(f.w,f.a)
            AND v.id=substr(ref.value,1,instr(ref.value,'@')-1)
            AND v.version=substr(ref.value,instr(ref.value,'@')+1)""")
    scopes = db.exec_driver_sql("""SELECT DISTINCT w,a FROM issue WHERE category='payment'
        AND provisional=0 AND effect_state!='posted'""").all()
    for w, a in scopes:
        scope = (w, a)
        inventory = Inventory(db, scope)
        advanced = set()
        for issue in db.exec_driver_sql("""SELECT id FROM issue WHERE (w,a)=(?,?) AND category='payment'
                AND provisional=0 AND effect_state!='posted' ORDER BY id""", scope).scalars().all():
            refresh_findings(db, scope, inventory, advanced, payment_pass=True, only=issue)


def downgrade():
    # Published findings and historical evidence remain available after downgrade.
    pass
