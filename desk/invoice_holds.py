"""Customer instructions that suspend all payments against a specific invoice."""
import re
from functools import lru_cache
from itertools import groupby
from operator import itemgetter


HOLD_OUTCOME = "Invoice payments on hold"

_PAYMENTS = (r"(?:(?:(?:any|all|further|incoming|new|future)\s+)*(?:payments|transfers|deposits|funds)"
             r"|(?:any|each|every)\s+(?:(?:further|incoming|new|future)\s+)*(?:payment|transfer|deposit))")
_HOLD = (r"(?:(?:do\s+not|don['’]t|never)\s+(?:apply|allocate|post|use)|hold|pause|stop|suspend)\s+"
         + _PAYMENTS)
_RELEASE = (r"(?:(?:release|lift|remove)\s+(?:the\s+)?(?:invoice-wide\s+)?payment\s+hold"
            r"|resume\s+(?:(?:applying|posting|allocating)\s+)?payments)")
_POLITE = r"(?:(?:please|kindly)\s+)?"
_CONDITION = re.compile(r"[\s,]*(?:until|pending|while|unless|for\s+now)\b", re.I)
_NEXT_CLAUSE = re.compile(r"[.!?](?=\s|$)|;|\b(?:and|but|then)\s+(?=(?:please\s+)?"
                          r"(?:do\s+not|don['’]t|hold|stop|cancel|pause|use|apply|confirm|release)\b)", re.I)


@lru_cache(maxsize=256)
def _orders(invoice):
    target = r"""(?:invoice\s+)?["'“‘]?""" + re.escape(invoice) + r"""["'”’]?"""
    prefix = r"(?:(?:for|on|regarding)\s+)?" + target + r"\s*[,;:\u2013\u2014-]?\s+"
    destination = r"\s+(?:to|on|for|against)\s+" + target

    def scoped(command):
        return rf"(?:{prefix}{_POLITE}{command}|{_POLITE}{command}{destination})"

    # Bind the invoice to the command itself. A bill in a subsequent condition
    # or a transfer reference after "hold payment" does not set invoice scope.
    place_hold = r"(?:put|place)\s+" + _PAYMENTS
    hold = re.compile(r"(?:^|(?<=[.!?;\n]))\s*(?:" + scoped(_HOLD) + "|" +
                      scoped(place_hold) + r"\s+on\s+hold)" +
                      r"(?=\s*(?:$|[.!;](?:\s|$)|,|\b(?:until|pending|while|unless|for\s+now)\b))", re.I)
    release = re.compile(r"\s*" + scoped(_RELEASE) + r"\s*[.!]?\s*", re.I)
    return hold, release


def invoice_payment_held(db, scope, invoice):
    """Read the latest explicit invoice instruction across this account's complaints."""
    hold, release = _orders(invoice)
    messages = db.exec_driver_sql("""SELECT r.message IS NULL AS new_message,r.received,m.body
        FROM message m LEFT JOIN intake_receipt r
          ON (r.w,r.a,r.complaint,r.message)=(m.w,m.a,m.complaint,m.id)
        WHERE m.w=? AND m.a=? AND m.sender='customer'
        ORDER BY new_message DESC,r.received DESC""", scope)
    # The in-flight customer message is visible before intake writes its receipt.
    # A release must be strictly later than a hold, even for tied historical timestamps.
    for _, simultaneous in groupby(messages, key=itemgetter(0, 1)):
        released = False
        for _, _, body in simultaneous:
            if hold.search(body):
                return True
            if release.fullmatch(body):
                released = True
        if released:
            return False
    return False


def transfer_correspondence(text, invoices):
    """Exclude invoice orders and their conditions from transfer-specific disputes."""
    for invoice in invoices:
        hold, release = _orders(invoice)
        if release.fullmatch(text):
            return ""
        for match in reversed(list(hold.finditer(text))):
            end = match.end()
            if condition := _CONDITION.match(text, end):
                boundary = _NEXT_CLAUSE.search(text, condition.end())
                end = boundary.start() if boundary else len(text)
            text = text[:match.start()] + " " + text[end:]
    return text
