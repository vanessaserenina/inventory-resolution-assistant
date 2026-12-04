import json


def record_event(db, scope, case, kind, actor, details, *, material):
    """Caller owns the write transaction and has acquired its write lock."""
    args = (scope["w"], scope["a"], case)
    if material:
        previous = db.exec_driver_sql("SELECT state FROM complaint WHERE w=? AND a=? AND id=?", args).scalar_one()
        db.exec_driver_sql("""UPDATE complaint SET facts_revision=facts_revision+1,state='Open'
                           WHERE w=? AND a=? AND id=?""", args)
        if previous != "Open":
            record_event(db, scope, case, "complaint_reopened", actor,
                         {"previous_state":previous,"cause":kind}, material=False)
    revision = db.exec_driver_sql("SELECT facts_revision FROM complaint WHERE w=? AND a=? AND id=?",
                                  args).scalar_one()
    db.exec_driver_sql("""INSERT INTO history(w,a,complaint,seq,kind,actor,facts_revision,details)
        SELECT ?,?,?,COALESCE(MAX(seq),0)+1,?,?,?,? FROM history
        WHERE w=? AND a=? AND complaint=?""",
        (*args,kind,actor,revision,json.dumps(details),*args))
    return revision
