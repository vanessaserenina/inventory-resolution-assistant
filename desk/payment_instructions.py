"""Payment instruction patterns shared by invoice and transfer assessment."""
import re


PAYMENT_COMMAND = r"do\s+not|don['’]t|never|use|apply|allocate|post|hold|pause|stop|cancel"
COMMAND = rf"{PAYMENT_COMMAND}|confirm|check|verify"
CONSENT = r"(?:consent|authorization|approval|confirmation)"
RETRACT = (r"(?:withdraw(?:s|n|ing)?|withdrew|retract(?:s|ed|ing)?|revok(?:e[ds]?|ing))\s+"
           rf"(?:(?:my|our|the|previous|prior|earlier|payment)\s+)*{CONSENT}\b")
MODIFIERS = r"(?:(?:now|hereby|formally|explicitly|already|actually|yet|ever|still)\s+)*"
RETRACTION = r"(?:withdrawn|revoked|retracted)"
PERFECT = r"(?:has|have|had)"
BE = r"(?:is|was|are|were)"
REVOKED = re.compile(rf"\s+(?:{BE}|{PERFECT}\s+{MODIFIERS}been)\s+{MODIFIERS}{RETRACTION}\b", re.I)
# For a named consent statement, an unresolved status also requires finance.
# Only a definite statement of standing consent or denial of retraction is neutral.
CONSENT_STATUS = re.compile(r"\s+(?:is|was|are|were|has|have|had|remain\w*|stand\w*|needs?|requires?|"
                            r"might|may|could|will|isn['’]t|wasn['’]t|hasn['’]t|haven['’]t)\b", re.I)
STANDING_CONSENT = re.compile(
    rf"\s+(?:(?:(?:{BE}|{PERFECT})\s+{MODIFIERS}(?:not|never)|(?:isn|wasn|aren|weren|hasn|haven|hadn)['’]t)"
    rf"\s+{MODIFIERS}(?:been\s+{MODIFIERS})?{RETRACTION}|"
    rf"(?:{BE}|remains?)\s+{MODIFIERS}(?:valid|effective|unconditional|in\s+(?:place|effect)|confirmed|granted)|"
    rf"(?:still\s+)?(?:stands?|applies))"
    r"\s*(?=$|[).!;]|,\s*$)", re.I)
AUTHORIZE = r"(?:approve|authori[sz]e|consent(?:\s+to)?)"
REFUSAL = (r"(?:(?:not|never|no\s+longer|cannot|\w+n['’]t)\s+"
           rf"{MODIFIERS}(?:approv(?:e|ed)|authori[sz](?:e|ed)|consent(?:ed)?)(?:\s+to)?|"
           rf"(?:withhold(?:ing)?|withheld|deny|denied|decline[ds]?)\s+(?:(?:my|our|the)\s+)?{CONSENT})")
PAYMENT_OBJECT = r"(?:(?:the|this|that|any)\s+)?(?:allocation|posting|application|use|payment|transfer|wire|deposit)"
HOLD_LIST = re.compile(
    r"\b(?:(?:do\s+not|don['’]t|never)\s+(?:apply|allocate|post|use)|hold|pause|stop|cancel|"
    rf"{REFUSAL}(?:\s+{PAYMENT_OBJECT})?(?:\s+(?:of|for|on))?|"
    rf"(?P<approval>{AUTHORIZE})\s+{PAYMENT_OBJECT}\s+(?:of|for|on)|"
    rf"{RETRACT}\s+(?:of|for|on)|(?P<passive>{CONSENT})\s+for)(?:\s*:\s*|\s+)", re.I)

WITHDRAWAL = re.compile(
    r"\b(?:do\s+not|don['’]t|never)\s+(?:allocate\b|(?:post|apply|use)\s+(?:(?:this|that|the|our|my)\s+)?"
    r"(?:payment|wire|transfer|deposit|allocation|funds)\b)"
    r"|\b(?:hold|pause|stop|cancel)\s+(?:(?:this|that|the|our|my|its)\s+)?(?:allocation|payment|transfer)\b"
    rf"|\b{RETRACT}"
    rf"|\b{REFUSAL}\s+{PAYMENT_OBJECT}\b"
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
