"""Payment instruction patterns shared by invoice and transfer assessment."""
import re


COMMAND = r"do\s+not|don['’]t|never|use|apply|allocate|post|hold|pause|stop|cancel|confirm|check|verify"
CONSENT = r"(?:consent|authorization|approval|confirmation)"
RETRACT = (r"(?:withdraw(?:s|n|ing)?|withdrew|retract(?:s|ed|ing)?|revok(?:e[ds]?|ing))\s+"
           rf"(?:(?:my|our|the|previous|prior|earlier|payment)\s+)*{CONSENT}\b")
REVOKED = re.compile(r"\s+(?:is|was|are|were|(?:has|have|had)\s+been)\s+"
                     r"(?:(?:hereby|now)\s+)?(?:withdrawn|revoked|retracted)\b", re.I)
HOLD_LIST = re.compile(
    r"\b(?:(?:do\s+not|don['’]t|never)\s+(?:apply|allocate|post|use)|hold|pause|stop|cancel|"
    rf"{RETRACT}\s+(?:of|for|on)|(?P<passive>{CONSENT})\s+for)(?:\s*:\s*|\s+)", re.I)

WITHDRAWAL = re.compile(
    r"\b(?:do\s+not|don['’]t|never)\s+(?:allocate\b|(?:post|apply|use)\s+(?:(?:this|that|the|our|my)\s+)?"
    r"(?:payment|wire|transfer|deposit|allocation|funds)\b)"
    r"|\b(?:hold|pause|stop|cancel)\s+(?:(?:this|that|the|our|my|its)\s+)?(?:allocation|payment|transfer)\b"
    rf"|\b{RETRACT}"
    rf"|\b{CONSENT}(?:\s+for\s+(?:that|this|the)\s+(?:transfer|payment|allocation))?{REVOKED.pattern}"
    r"|\bleave\s+(?:it|(?:that|this|the)\s+(?:transfer|payment|deposit))\s+unapplied\b", re.I)

PRONOUN_WITHDRAWAL = re.compile(
    r"\b(?:(?:cancel|pause|hold|stop)|(?:do\s+not|don['’]t|never)\s+(?:post|apply|allocate|use))\s+"
    r"(?:(?:it|that\s+one|this\s+one)\b|(?:(?:either|both|all|any)\s+(?:of\s+)?)?"
    r"(?:these|those)\s+(?:payments|transfers|deposits|wires)"
    r"(?=\s*$|[.!?]|\s+(?:until|pending|while|unless)\b))", re.I)

# Use the withdrawal matchers themselves when looking for the next instruction.
# This includes passive withdrawals such as "authorization for BANK-A is revoked".
TRANSFER_RESTRICTION = rf"(?:{HOLD_LIST.pattern}|{WITHDRAWAL.pattern}|{PRONOUN_WITHDRAWAL.pattern})"
TRANSFER_START = rf"(?:{TRANSFER_RESTRICTION}|(?:{COMMAND}|withdraw|retract|revoke|i|we|my|our)\b)"
POLITE = r"(?:(?:please|kindly|then|instead|also|separately|additionally)\s+)*"
JOIN = r"(?:[,\n]\s*|\b(?:and|but|then)\s+)"
