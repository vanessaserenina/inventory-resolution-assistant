"""Match payment references and retain customer disputes across linked complaints."""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

from .correspondence import courtesy_text
from .evidence import payment_family
from .invoice_holds import transfer_correspondence
from .payment_instructions import (AUTHORIZE, COMMAND, CONSENT, CONSENT_STATUS, HOLD_LIST, JOIN, PAYMENT_COMMAND,
                                   PAYMENT_OBJECT, POLITE, PRONOUN_WITHDRAWAL, STANDING_CONSENT, TRANSFER_START,
                                   WITHDRAWAL)
from .routing import disclaims_reference, mentioned

PAYMENT_ALIASES = ("reference", "transfer_id", "remittance")
REFERENCE_LABEL = re.compile(
    r"\b(?:bank|payment|transfer|remittance|wire)\s+(?:references?\b|refs?\b\.?)"
    r"(?:\s+(?:numbers?|no\.?))?(?:\s+(?:is|was|are|were))?\s*[:=#]?\s*", re.I)
REFERENCE_VALUE = re.compile(r"""["“]([^"”]+)["”]|['‘]([^'’]+)['’]|([^\s,;!?]+)""")
# An alternative may be an unknown, entirely alphabetic identifier.
NEXT_REFERENCE = re.compile(r"(?:\s*[,;|/]\s*(?:(?:and/or|and|or)\b\s*)?|\s+(?:and/or|and|or)\b\s*)", re.I)
EITHER_REFERENCE = re.compile(r"(?P<left>[\w-]+)\s+(?:and/or|or)\s+(?P<right>[\w-]+)", re.I)
LIST_MARKER = r"(?:[-*•]|\(?\d+[.)])[ \t]+"
LIST_INTRO = re.compile(r"[\w][\w'’ \t-]*:\s*(?:" + LIST_MARKER + r")?")
LIST_PREFIX = re.compile(
    r"(?:(?:either|both|any|all)\s+(?:of\s+)?)?"
    r"(?P<heading>(?:the\s+following|these)\s+(?:(?:(?:bank|payment)\s+)?references?|transfers?|payments?|deposits?|wires?)"
    r"(?:\s*:\s*|\s+))?(?:" + LIST_MARKER + r")?", re.I)
OPERAND_END = re.compile(r"\s*$|[.!?](?=\s|$)|\s+(?:until|pending|while|unless|if|whether|for|to|on)\b", re.I)
COORDINATOR = re.compile(r"(?:\s*[,;|&/]\s*(?P<conjunction>(?:and/or|and|or)\s+)?|\s+(?:and/or|and|or)\s+|"
                         r"[ \t]*\r?\n[ \t]*" + LIST_MARKER + r")", re.I)
LIST_NEWLINE = re.compile(r"[ \t]*\r?\n[ \t]*(?=\S)")
NEXT_INSTRUCTION = re.compile(r"(?:(?:please|then|instead)\s+)*(?:" + COMMAND +
                              r"|but|for|regarding|whether|if|until|i|we|my|our)\b", re.I)
NEW_CLAUSE = re.compile(r"\b(?:" + COMMAND + r"|while|unless|until|if|whether|because|instead|but|when)\b", re.I)
APPROVAL_SUBJECT = rf"(?:this|that|my|our)\s+{CONSENT}\b"
CONSENT_NOUN = re.compile(rf"\b{CONSENT}\b", re.I)
# Recover references in an unfamiliar list introduction only within the withdrawal.
# Mentions in conditions, explanations or a subsequent instruction have their own scope.
HOLD_SCOPE_END = re.compile(r"[.!?;]|\n[ \t]*\r?\n|\b(?:while|unless|pending|to|but|because|instead|"
                            rf"before|after|except|rather|when|once)\b|\b{APPROVAL_SUBJECT}|\b"
                            + NEXT_INSTRUCTION.pattern, re.I)
OPERAND_LABEL = re.compile(
    rf"(?:the\s+)?{REFERENCE_LABEL.pattern}|"
    r"(?:the\s+)?(?:(?:allocation|application|posting|use)\s+of|"
    r"(?:(?:bank|payment|transfer|remittance|wire)\s+)?references?|transfers?|payments?|deposits?|wires?)"
    r"(?:\s*:\s*|\s+)|(?:the|identified\s+by)\s+", re.I)
DIRECT_OPERAND = re.compile(r"""["“]([^"”\n]+)["”]|['‘]([^'’\n]+)['’]|([^\s,;|&/!?"'“”‘’]+(?<!\.))""")
# An unseen, unquoted name can contain spaces. Accept its tail only before a
# list separator, without crossing an imported identifier or a new instruction.
UNRESOLVED_TAIL = re.compile(r"(?:[ \t]+(?!(?:and|or|but|until|while|if|whether|to|for|use|apply|"
                             r"is|was|has|are|were|have)\b)[\w-]+)+(?="
                             + COORDINATOR.pattern + "|" + CONSENT_STATUS.pattern + ")", re.I)
REQUEST_CLAUSE = re.compile(
    r"(?:(?:can|could|would|will)\s+you\b|(?:please\s+|kindly\s+)?"
    r"(?:confirm|check|verify|tell|advise|explain|show|send|provide)\s+"
    r"(?:whether|if|that|when|why|how|which|what|the|me|us|a|an|it|its)\b)", re.I)
USE_INSTEAD = re.compile(r"\buse\s+([\w-]+)\s+instead\b", re.I)
SEPARATE_PAYMENT = re.compile(r"\b(?:another|additional|separate|second)\s+(?:payment|transfer|deposit|wire)\b", re.I)
DIRECTIVE_BREAK = re.compile(r"[.!;\n]|(?<=\?)|" + JOIN + "(?=" + POLITE + TRANSFER_START + ")", re.I)
WITHDRAWN_REFERENCE = re.compile(r"\s+(?:of|on)\s+(?:(?:the|our|my)\s+)?", re.I)
PAYMENT_PRONOUN = re.compile(r"\b(?:it|its|(?:this|that)\s+(?:transfer|payment|wire|deposit|allocation))\b", re.I)
# Examine the words immediately before this verb. A denial earlier in the
# message cannot cancel a separate withdrawal, and a denial never grants consent.
NEGATED_DIRECTIVE = re.compile(
    r"\b(?:not(?:\s+to)?|\w+n['’]t|never)\s+(?:(?:ever|yet|actually|formally|explicitly)\s+)*$", re.I)
AFFIRMATIVE_APPROVAL = re.compile(r"^\s*(?:(?:i|we)\s+(?:(?:hereby|now|explicitly)\s+)?|please\s+)?$", re.I)
GIVEN_OR_LOOKED_UP = re.compile(
    r"\s*(?:(?:i|we)\s+(?:(?:have\s+)?(?:given|granted)|give|gave|grant)|"
    r"(?:please\s+)?(?:look\s+up|check|verify))\s+(?:(?:my|our|the)\s+)?", re.I)
END_OF_STATEMENT = re.compile(r"\s*(?:$|[.!;)]|,\s*$)")
APPROVAL_DESTINATION = re.compile(r"\s+(?:to|for|on)\s+(?:invoice\s+)?INV-[\w-]+", re.I)
# Punctuation or wrapping can introduce a condition on the preceding instruction.
# In a direct timing question the auxiliary precedes the subject ("when will
# my delivery arrive?"). In a condition the subject comes first.
WHEN_CONDITION = (r"when(?!\s+(?:(?:exactly|roughly|typically)\s+)?"
                  r"(?:am|is|are|was|were|will|would|can|could|shall|should|do|does|did|has|have|had)\b)")
CONDITION = (rf"(?:only\s+)?(?:if|{WHEN_CONDITION}|once|after|before|until|unless|provided|providing|pending|"
             r"subject\s+to|on\s+(?:the\s+)?condition\s+that)\b")
NEGATED_APPROVAL_STATUS = r"(?:(?:is|was|remains?)\s+(?:not|never)|(?:is|was)n['’]t)"
COVERAGE_MODIFIER = r"(?:(?:explicitly|expressly|specifically|also|still)\s+)*"
CURRENT = r"(?:(?:now|currently|still)\s+)?"
POSITIVE_COVERAGE = rf"(?:covers|includes|applies\s+to|is\s+{CURRENT}(?:valid|effective)\s+for)"
LIST_COVERAGE = rf"{COVERAGE_MODIFIER}(?:{POSITIVE_COVERAGE}|authori[sz]es|permits|extends\s+to)"
NEGATIVE_LIST = rf"{CURRENT}(?:{LIST_COVERAGE}\s+neither|neither\s+{LIST_COVERAGE})"
COVERAGE_DENIAL = (rf"(?:{NEGATIVE_LIST}|"
                   rf"{COVERAGE_MODIFIER}(?:does|did)(?:\s+not|n['’]t)\s+{COVERAGE_MODIFIER}(?:cover|include)|"
                   rf"(?:never|no\s+longer)\s+(?:covers|includes)|{COVERAGE_MODIFIER}excludes|"
                   rf"does\s+{COVERAGE_MODIFIER}exclude)")
STANDING_COVERAGE = r"(?:(?:(?:also|still)\s+)?(?:covers|includes)|does\s+(?:cover|include))"
DIRECT_COVERAGE = re.compile(rf"\s+(?:(?P<excluded>{COVERAGE_DENIAL})|{STANDING_COVERAGE})\s+", re.I)
EXCLUSIVE = r"(?:only|solely|exclusively)"
EXCLUSIVE_LINK = re.compile(
    rf"\s+{CURRENT}(?:{EXCLUSIVE}\s+{POSITIVE_COVERAGE}|{POSITIVE_COVERAGE}\s+{EXCLUSIVE}|"
    rf"(?:is\s+{CURRENT})?(?:limited|restricted)\s+to|applies\s+{EXCLUSIVE}\s+to|"
    rf"is\s+{CURRENT}(?:(?:valid|effective)\s+{EXCLUSIVE}|{EXCLUSIVE}\s+(?:valid|effective))\s+for)\s+", re.I)
DENIED_LINK = re.compile(rf"\s+(?:{COVERAGE_DENIAL}|(?:is|was|remains|has\s+been)\s+"
                         r"(?:not\s+(?:valid|effective)|no\s+longer\s+(?:valid|effective)|invalid|void|"
                         r"withdrawn|revoked|retracted)\s+for)\s+", re.I)
STANDING_LINK = re.compile(rf"\s+{CURRENT}(?:{STANDING_COVERAGE}|{POSITIVE_COVERAGE})\s+", re.I)
TRAILING_EXCLUSIVE = re.compile(rf"\s+{EXCLUSIVE}\s*$", re.I)
SET_LANGUAGE = re.compile(rf"\b(?:{EXCLUSIVE}|limited|restricted|except|excluding|other\s+than|exception|"
                          r"all|any|both|every|either)\b", re.I)
TRANSFER_DOMAIN = re.compile(r"(?:^|(?<=[.!?;]))\s*(?:of|among|out\s+of)\s+(?P<names>[^.!?;]+)$", re.I)
ALL_TRANSFERS = re.compile(r"\s*(?:(?:all|any|every|either|both)(?:\s+of)?\s+)?(?:the\s+)?"
                           r"(?:(?:bank|approved|previously\s+approved)\s+)?(?:transfers?|payments?|wires?|deposits?)\s*", re.I)
APPROVAL_STATUS_INTRO = (rf"(?:\s+(?:no\s+longer|still|now|already))?"
                         rf"(?:{CONSENT_STATUS.pattern}|\s+(?:applies|depends|expired|expires|lapsed|ended)\b)")
NAMED_STATUS_INTRO = rf"(?:{APPROVAL_STATUS_INTRO}|\s+(?:{COVERAGE_DENIAL}|{STANDING_COVERAGE})\b)"
APPROVAL_STATEMENT = re.compile(rf"\b{APPROVAL_SUBJECT}{APPROVAL_STATUS_INTRO}", re.I)
# Find the reference complement of an approval statement independently of
# whether finance recognizes its status. Stop before a condition, explanation
# or separate instruction: a reference inside one of those has its own role.
SCOPE_PREPOSITION = r"(?:for|to|on|regarding|about)"
EXCEPTION = r"(?:except(?:\s+for)?|excluding|other\s+than|with\s+the\s+exception\s+of)\b"
STATUS_CLAUSE_END = (rf"{CONSENT}|but|{EXCEPTION}|because|please|{CONDITION}(?!\s+(?:for|to)\b)|while|whether|"
                     r"(?:conditional|contingent|depends?)\s+(?:on|upon)|"
                     r"(?:wait|look|ask|check|search)(?:s|ing)?\s+for|check|verify|investigate|email|send")
# An omitted copula leaves the whole predicate, e.g. "but no longer valid
# for B". Stop before another clause or a masked transfer in an operand list.
BARE_STATUS_LINK = (rf"(?!\s+(?:{COMMAND}|i|we|my|our|the|this|that)\b)"
                    rf"(?:\s+(?!(?:and|x+|{STATUS_CLAUSE_END})\b)[\w'’-]+)+?\s+{SCOPE_PREPOSITION}\b")
# In "but not the transfer B", let operand_list resolve the original text.
# Only a direct operand can bind a target. A condition starts its own clause.
AFTER_NEGATION = rf"\s+(?!(?:{STATUS_CLAUSE_END})\b)(?=\S)"
NEGATED_TARGET = rf"\s+not{AFTER_NEGATION}"
STATUS_BOUNDARY = (rf"{STATUS_CLAUSE_END}|and(?=(?:\s+it)?{NAMED_STATUS_INTRO}|{BARE_STATUS_LINK}|{NEGATED_TARGET}|"
                   rf"\s+(?:i|we|my|our|the|this|that|{COMMAND})\b)")
# condition_syntax masks a known identifier with x's, preserving offsets.
STATUS_WORDS = (rf"""(?:(?:\s+|{NEXT_REFERENCE.pattern}(?=["“'‘(]?x+\b))"""
                rf"""(?!(?:{STATUS_BOUNDARY})\b)(?:["“'‘(]x+["”'’)]|[\w'’-]+))+\s*""")
APPROVAL_PREDICATE = re.compile(
    rf"(?P<subject>(?:^|[.!?;,:\n]|\b(?:and|but|however)\b)\s*(?:(?:my|our|the|this|that)\s+)?{CONSENT}\b"
    rf"|\b{CONSENT}(?={NAMED_STATUS_INTRO}))"
    r"(?!\s+(?:of|from)\b)" + STATUS_WORDS, re.I)
STATUS_JOIN = r"(?:(?:[,;]\s*)?(?:and|but)\b|[,;])"
# An aside can qualify the first status without changing the subject of the
# next sentence. Only a pure corroboration can be discarded when binding it.
APPROVAL_ASIDE = r"(?:\([^().!?;\n]+\)|,\s*as\s+[^,.!?;\n]+)"
CORROBORATION = re.compile(r"(?:,\s*|\(\s*)as\s+(?:(?:already|previously)\s+)?"
                           r"(?:confirmed|agreed|discussed|noted|stated)\s*\)?(?=\s*(?:[.!?;]|$))", re.I)
SENTENCE_LINK = r"(?:and|however|but|yet|nevertheless|nonetheless|in\s+contrast|on\s+the\s+other\s+hand)"
PRONOUN_SUBJECT = rf"(?:[.;]\s*(?:{SENTENCE_LINK},?\s+)?|,?\s*{SENTENCE_LINK},?\s+)it\b"
CONTINUED_APPROVAL = re.compile(
    rf"(?P<subject>(?:{STATUS_JOIN}|(?P<aside>{APPROVAL_ASIDE})?{PRONOUN_SUBJECT})(?={NAMED_STATUS_INTRO})|"
    rf"(?P<exception>[,.;]?\s*(?:but\s+)?{EXCEPTION}(?:\s*:)?)(?=\s+(?!(?:{CONDITION}|whether)\b))|"
    rf"(?P<bare>{STATUS_JOIN})(?={BARE_STATUS_LINK}|{NEGATED_TARGET}))"
    + STATUS_WORDS, re.I)
TRANSFER_COMPLEMENT = re.compile(rf"\s+{SCOPE_PREPOSITION}\s+", re.I)
OBJECT_SEPARATOR = re.compile(r"\s+")
COORDINATED_COMPLEMENT = re.compile(rf"{TRANSFER_COMPLEMENT.pattern}|(?<=\bnot){AFTER_NEGATION}", re.I)
UNSEEN_TRANSFER = re.compile(
    r"""["'“‘]?(?:bank|wire|transfer|remittance|payment)[-_/][\w./-]+\b""", re.I)
LIST_ITEM_BOUNDARY = re.compile(
    rf"\b(?:{STATUS_CLAUSE_END}|{COMMAND}|{SCOPE_PREPOSITION})\b|{CONSENT_STATUS.pattern}|[.!?;]", re.I)
CONDITION_START = re.compile(
    rf"(?<![.!?;,\s])(?P<separator>^|[.!?;,\s]+)(?:but\s+)?"
    rf"(?:(?P<subject>{APPROVAL_SUBJECT}){APPROVAL_STATUS_INTRO}|"
    rf"{CONDITION})", re.I)
APPROVAL_STATUS_END = re.compile(rf"{DIRECTIVE_BREAK.pattern}|\b{APPROVAL_SUBJECT}", re.I)
# A denial may name the condition being denied. A following restriction or
# contrast needs its own decision ("not contingent on X, but only valid if Y").
DENIED_CONDITION = re.compile(
    rf"\s+{NEGATED_APPROVAL_STATUS}\s+(?:conditional|contingent)"
    rf"(?:\s+(?:on|upon)(?:\s+(?!(?:and|but|yet|though|although|however|except|only|{CONDITION})\b)[\w'-]+)+)?", re.I)
# A list comma belongs to the condition until the customer begins a separate
# instruction. Opaque references have already been masked at this point.
DIRECTIVE_INTRO = rf"\s*(?:(?:and|but)\s+)?{POLITE}"
VERIFICATION = r"(?:check|confirm|verify)"
SEPARATE_INSTRUCTION = (rf"(?:{PAYMENT_COMMAND}|{AUTHORIZE}|withdraw|revoke|retract|"
                        rf"(?:i|we)(?!\s+{VERIFICATION}\b))")
CONDITION_CHAR = rf"(?:[^.!?;,]|,(?!{DIRECTIVE_INTRO}{SEPARATE_INSTRUCTION}\b))"
CONDITION_WITH_DIRECTIVE = re.compile(
    rf"{CONDITION_CHAR}*?(?P<comma>,){DIRECTIVE_INTRO}(?:(?:i|we)\s+)?"
    rf"(?:{AUTHORIZE}\s+{PAYMENT_OBJECT}\b|(?P<named_hold>{HOLD_LIST.pattern})[\"“'(]?x+\b)", re.I)
# These complete consequences perform no financial action. An additional
# qualification or approval in the same clause must still be assessed.
RECEIPT_METHOD = r"(?:by|via)\s+(?:e-?mail|post|mail|courier|text|sms)"
# Read the addressee in the recipient slot regardless of case. Stop before
# a delivery modifier, payment instruction or condition rather than swallowing it as a name.
RECIPIENT_WORD = (
    rf"(?!(?:{CONDITION}|{COMMAND}|{AUTHORIZE}|{CONSENT}|{PAYMENT_OBJECT}|withdraw|revoke|retract|"
    r"and|but|or|then|by|via|to|receipt|x+)\b)"
    r"[^\W\d_](?:[^\W\d_]|[\u0300-\u036f]|['’‐‑-](?=[^\W\d_]))*"
)
RECIPIENT_NAME_PART = rf"{RECIPIENT_WORD}(?:[ \t]+{RECIPIENT_WORD})*"
# The optional surname comma belongs only to the recipient slot. Apply the
# same instruction boundary used for commas in the surrounding condition.
SURNAME_COMMA = rf"[ \t]*,(?!{DIRECTIVE_INTRO}{SEPARATE_INSTRUCTION}\b)[ \t]*"
RECEIPT_RECIPIENT = rf"(?:[\w+%-]+@[\w-]+|{RECIPIENT_NAME_PART}(?:{SURNAME_COMMA}{RECIPIENT_NAME_PART})?)"
RECEIPT_ADDRESS = rf"to\s+{RECEIPT_RECIPIENT}"
RECEIPT_DELIVERY = (
    rf"(?:\s+{RECEIPT_METHOD}(?:\s+{RECEIPT_ADDRESS})?"
    rf"|\s+{RECEIPT_ADDRESS}(?:\s+{RECEIPT_METHOD})?)?"
)
NONFINANCIAL_CONSEQUENCE = re.compile(
    rf"{CONDITION_CHAR}*?,\s*{POLITE}(?:(?:send|email|provide)\s+(?:{RECEIPT_RECIPIENT}\s+)?"
    rf"(?:(?:a|the)\s+)?(?:copy\s+of\s+(?:the\s+)?)?receipt{RECEIPT_DELIVERY}|"
    r"(?:the\s+)?(?:customer|recipient|warehouse)\s+signs?\s+(?:for\s+)?(?:the\s+)?(?:delivery|shipment))"
    r"\s*[.!]?\s*$", re.I)
CONSENT_DETERMINER = r"(?:my|our|the|this|that)"
# Read the condition first, then decide whether the preceding text already
# contains an instruction that it qualifies. Introductory prose is unrestricted.
CLAUSE_CONDITION = re.compile(
    rf"(?:^|(?<=[.!?;,:\n]))(?P<prefix>[^.!?;,:\n]*?)(?P<intro>\b{CONDITION})", re.I)
REQUEST_BEFORE_CONDITION = re.compile(
    rf"^\s*{POLITE}(?:{COMMAND}|{AUTHORIZE}|send|email|provide|request|withdraw|revoke|retract)\b", re.I)
# A full stop before a new instruction is a real boundary. Other internal
# periods can be ambiguous, for example in "dated Dec. 10, my approval ...".
FRAGMENT_PERIOD = re.compile(
    rf"\.(?=[ \t]*[^\s.!?;,])(?![ \t]*(?:{CONDITION}|{CONSENT_DETERMINER}\s+{CONSENT}\b|"
    rf"{POLITE}(?:{COMMAND}|{AUTHORIZE}|i|we|send|email|provide|request|withdraw|revoke|retract)\b))", re.I)
# Consume the next prerequisite together with its conjunction. This keeps
# “and only if” attached even when a comma precedes it.
CONDITION_BOUNDARY = re.compile(
    rf"(?:,{DIRECTIVE_INTRO}|,?\s+(?:and|or|but)\s+{POLITE})(?P<intro>{CONDITION})"
    rf"|[.!?;]|,(?={DIRECTIVE_INTRO}{SEPARATE_INSTRUCTION}\b)", re.I)
CONDITION_SUBJECT = re.compile(
    rf"(?:(?P<delimiter>,\s*(?:then\s+)?|\s+then\s+)|\s+(?={CONSENT_DETERMINER}\s+))"
    rf"(?P<subject>(?:{CONSENT_DETERMINER}\s+)?{CONSENT}\b)"
    rf"(?={NAMED_STATUS_INTRO}|{EXCLUSIVE_LINK.pattern}|\s+{SCOPE_PREPOSITION}\b)", re.I)
EMBEDDED_SUBJECT = re.compile(r"\b(?:that|whether|check(?:s|ed|ing)?|confirm(?:s|ed|ing)?|verif(?:y|ies|ied|ying))$", re.I)
APPROVAL_TARGET = re.compile(r"\b(?:x+|all|any|every|either|neither|both)\b", re.I)
NEGATIVE_LIST_LINK = re.compile(rf"\s+{NEGATIVE_LIST}\b", re.I)
NEGATIVE_JOIN = re.compile(rf"\bnor\b(?:\s+{CURRENT}{LIST_COVERAGE}\b)?", re.I)


def withdrawal_instruction(pattern, clause):
    return next((m for m in pattern.finditer(clause)
                 if not NEGATED_DIRECTIVE.search(clause[:m.start()])), None)


_OTHER_TOPIC = re.compile(r"\b(?:switching topics|new subject|"
                          r"(?:i mean|regarding|switch(?:ing)? to|now about)\s+(?:the |our )?"
                          r"(?:delivery|shipment|pricing|shortage|discount))\b", re.I)
# Only a positive identification displaces a candidate for a cancellation
# hold. A mention, hypothetical or denial cannot release that candidate.
_SWITCH = re.compile(
    r"""^\s*(?:for\s+INV-[\w-]+,?\s+)?(?:correction\s*[:,]\s*)?"""
    r"""(?:(?:i|we)\s+(?:now\s+)?(?:mean|confirm|am referring to|are referring to)|"""
    r"""(?:please\s+)?use|the correct (?:payment |bank )?reference is)\s+"""
    r"""(?:(?:a|an|the|our|my)\s+)?(?:(?:different|another|second|separate)\s+)?"""
    r"""(?:(?P<label>bank|transfer|payment|deposit|wire|remittance)(?:\s+(?:ref|reference))?\s+)?"""
    r"""["'“‘]?(?P<ref>[\w./-]+)["'”’]?(?:\s+instead)?(?:\s+(?:on|for)\s+INV-[\w-]+)?\s*$""", re.I)


@lru_cache(maxsize=128)
def _alias_pattern(aliases):
    names = "|".join(re.escape(alias) for alias in sorted(aliases, key=lambda s: (-len(s), s)))
    return re.compile(r"(?<![\w-])(?:" + names + r")(?![\w-])", re.I)


def parenthetical_notes(text):
    """Yield balanced outer notes, including any nested parentheses."""
    start = depth = 0
    for index, char in enumerate(text):
        if char == "(":
            if not depth:
                start = index + 1
            depth += 1
        elif char == ")" and depth:
            depth -= 1
            if not depth:
                yield start, index


def note_restrictions(note, aliases):
    """Read a note as evidence or a restriction. A reference lookup is not a withdrawal."""
    withdrawal = withdrawal_instruction(WITHDRAWAL, note) or withdrawal_instruction(PRONOUN_WITHDRAWAL, note)
    directive = any(not match["approval"] and
                    (not match["passive"] or CONSENT_STATUS.search(note, match.end()))
                    for match in HOLD_LIST.finditer(note))
    if not (withdrawal or directive or APPROVAL_PREDICATE.search(note)):
        return set(), False
    targets = withdrawal_targets(note, aliases)
    return targets, bool(withdrawal and not targets)


DOCUMENT_KIND = r"(?:invoices?|inv\.?|bills?|receipts?|orders?|payments?|remittances?|transfers?|bank)"
DOCUMENT_LABEL = r"(?:(?:ref(?:erence)?s?\b\.?[ \t]+)?(?:nos?|numbers?)|ref(?:erence)?s?)\b\.?"
DOCUMENT_VALUE_PREFIX = r"[ \t]*[:=#]?[ \t]*"
DOCUMENT_ID = rf"[\w/-]+(?:\.(?!(?:{CONSENT_DETERMINER}|i|we|please|{COMMAND})\b)[\w/-]+)*"
QUOTED_DOCUMENT_ID = r"""["“][^"”\n]+["”]|['‘][^'’\n]+['’]|\[[^\]\n]+\]"""
DOCUMENT_REFERENCE = re.compile(
    rf"""\b(?:{DOCUMENT_KIND}[ \t]+{DOCUMENT_LABEL}|inv\.|(?:nos?|refs?)\.(?={DOCUMENT_VALUE_PREFIX}["'“‘\[]?[\w./-]*\d))"""
    rf"(?:{DOCUMENT_VALUE_PREFIX}(?:{QUOTED_DOCUMENT_ID}|{DOCUMENT_ID}))?", re.I)


def clause_syntax(text):
    """Shield punctuation in evidence references while preserving offsets into the original reply."""
    # A quoted document ID may contain clause delimiters. The expression ends
    # at the identifier so punctuation introducing the next instruction survives.
    text = DOCUMENT_REFERENCE.sub(lambda m: re.sub(r"[.!?;,]", " ", m[0]), text)
    # The parser uses these offsets to recover the original evidence and transfer names.
    tokens = r"\b(?:e\.g\.|i\.e\.)|(?<![\w.+%-])[\w.+%-]+@[\w-]+(?:\.[\w-]+)+"
    text = re.sub(tokens, lambda m: m[0].replace(".", "_"), text, flags=re.I)
    text = re.sub(r"\.(?=\d)|(?<=\d),(?=\d)", "_", text)
    if "." in text and (CONSENT_NOUN.search(text) or HOLD_LIST.search(text)) and CONDITION_START.search(text):
        return protect_prerequisite_fragments(text)
    return text


def condition_syntax(text, identifiers):
    if identifiers:
        text = _alias_pattern(frozenset(identifiers)).sub(lambda m: "x" * len(m[0]), text)
    return clause_syntax(text)


def qualifies_subject(syntax, condition):
    boundary = APPROVAL_STATUS_END.search(syntax, condition.end())
    status = syntax[condition.end("subject"):boundary.start() if boundary else None].rstrip(" \t\r,.)")
    # Use the same affirmative statuses as consent naming a transfer. A change
    # to an outstanding approval with an unresolved status requires finance.
    if not (STANDING_CONSENT.fullmatch(status) or DENIED_CONDITION.fullmatch(status)):
        return True
    if boundary and boundary[0] == "\n":
        tail = syntax[boundary.end():].lstrip()
        continuation = CONDITION_START.match(tail)
        return bool(continuation and not continuation["subject"]
                    and not CONDITION_WITH_DIRECTIVE.match(tail, continuation.end()))
    return False


def leading_conditions(syntax, start=0):
    for match in CLAUSE_CONDITION.finditer(syntax, start):
        prefix = match["prefix"].rstrip()
        if (prefix.casefold().endswith(" that")
                or not (APPROVAL_PREDICATE.search(prefix) or HOLD_LIST.search(prefix)
                        or REQUEST_CLAUSE.search(prefix) or REQUEST_BEFORE_CONDITION.match(prefix))):
            yield match


def qualifies_previous_approval(reply, identifiers, before=None):
    syntax = condition_syntax(reply, identifiers)
    scope = syntax[:before]
    for condition in CONDITION_START.finditer(scope):
        if condition["subject"]:
            if qualifies_subject(scope, condition):
                return True
        else:
            prefix = syntax[:condition.start()].strip()
            reported = prefix.casefold().endswith(" that")
            if ((reported or not prefix or courtesy_text(prefix))
                    and not CONDITION_WITH_DIRECTIVE.match(syntax, condition.end())
                    and not NONFINANCIAL_CONSEQUENCE.match(syntax, condition.end())):
                return True
    return False


def join_payment_conditions(text, identifiers):
    """Keep a trailing condition in scope before splitting invoices or directives."""
    if not CONDITION_START.search(text) or not HOLD_LIST.search(text):
        return text
    # Match boundaries outside opaque identifiers; offsets refer to the original.
    syntax = condition_syntax(text, identifiers)
    chars = list(text)
    leading_ends = {m.end() for m in leading_conditions(syntax)}
    for condition in CONDITION_START.finditer(syntax):
        separator = condition["separator"]
        if not separator.strip(" \t") and condition.start() != 0 and condition.end() not in leading_ends:
            continue  # Already inline.
        # "Approve A. If finance confirms, I approve B." The condition belongs
        # to B. Keep the sentence break and keep the comma inside B's clause.
        if condition["subject"]:
            if not qualifies_subject(syntax, condition):
                continue
        elif following := CONDITION_WITH_DIRECTIVE.match(syntax, condition.end()):
            if not following["named_hold"]:
                chars[following.start("comma")] = " "
            continue
        start, end = condition.span("separator")
        chars[start:end] = " " * (end - start)
    return "".join(chars)


@dataclass
class TransferOperand:
    """One list item, including any spans recovered after an unfamiliar label."""
    start: int
    spans: list[tuple[int, int]] = field(default_factory=list)

    def identified(self, text, known):
        if any(known.fullmatch(text, left, right) or UNSEEN_TRANSFER.fullmatch(text, left, right)
               for left, right in self.spans):
            return True
        # A label can name an unimported identifier. A fragment of an
        # unidentified description after that label is still ambiguous.
        label = REFERENCE_LABEL.match(text, self.start)
        value = DIRECT_OPERAND.match(text, label.end()) if label else None
        return bool(value and value.span(value.lastindex) in self.spans and
                    (value.lastindex != 3 or any(boundary.match(text, value.end()) for boundary in
                                                 (OPERAND_END, COORDINATOR, CONSENT_STATUS))))


def operand_list(text, pos, known, *, passive=False, recover_until=None):
    def complete_name(pos):
        match = known.match(text, pos) if known else None
        return match and any(boundary.match(text, match.end()) for boundary in
                             (OPERAND_END, COORDINATOR, CONSENT_STATUS))

    item_start = pos
    heading = False
    if not complete_name(pos):
        prefix = LIST_PREFIX.match(text, pos)
        heading, pos = bool(prefix["heading"]), prefix.end()
        if not heading and (intro := LIST_INTRO.match(text, pos)):
            if not NEW_CLAUSE.search(intro[0]) and not (known and known.search(text, pos, intro.end())):
                heading, pos = True, intro.end()
    operands = []
    while pos < len(text):
        while (label := OPERAND_LABEL.match(text, pos)) and not complete_name(pos):
            # A label qualifier can start a real identifier, e.g. the bank
            # reference "Number One". Preserve a complete name at that boundary.
            pos = next((pos + sep.end() for sep in re.finditer(r"[\s:=#]+", label[0])
                        if complete_name(pos + sep.end())), label.end())
        item = DIRECT_OPERAND.match(text, pos)
        name = known.match(text, pos) if known else None
        if name and (not item or name.end() >= item.end()):
            start, end = name.span()
            pos = end
        elif item:
            start, end = item.span(item.lastindex)
            pos = item.end()
            if item.lastindex == 3 and known and (wrapped := known.search(text, start, end)):
                # Keep a reference enclosed in punctuation such as "(BANK-A)".
                if not re.search(r"\w", text[start:wrapped.start()] + text[wrapped.end():end]):
                    start, end = wrapped.span()
            elif item.lastindex == 3 and (tail := UNRESOLVED_TAIL.match(text, pos)):
                if not known or not known.search(text, pos, tail.end()):
                    end = pos = tail.end()
        else:
            break
        if not operands or operands[-1].start != item_start:
            operands.append(TransferOperand(item_start))
        operands[-1].spans.append((start, end))
        if passive and CONSENT_STATUS.match(text, pos):
            break
        separator = COORDINATOR.match(text, pos)
        if (separator and separator["conjunction"] and complete_name(separator.start("conjunction"))
                and not complete_name(separator.end())):
            # In "A; AND until ...", AND is the next reference.
            item_start = pos = separator.start("conjunction")
            continue
        if not separator and heading:
            separator = LIST_NEWLINE.match(text, pos)
        if not separator:
            # A partial parse (e.g. "the entries listed below: BANK-A") is
            # insufficient to discard named candidates for finance review.
            limit = len(text) if recover_until is None else recover_until
            candidate = known.search(text, pos, limit) if known and pos < limit else None
            if not candidate or HOLD_SCOPE_END.search(text, pos, candidate.start()):
                break
            if NEXT_INSTRUCTION.match(text, candidate.start()) and not complete_name(candidate.start()):
                break
            pos = candidate.start()
            continue
        item_start = pos = separator.end()
        if NEXT_INSTRUCTION.match(text, pos) and not complete_name(pos):
            break
        if recover_until is not None and pos >= recover_until:
            # Punctuation or "and the" can also introduce another list item.
            # Check only the label so punctuation inside an opaque name is safe.
            candidate = known.search(text, pos)
            if candidate and not LIST_ITEM_BOUNDARY.search(text, pos, candidate.start()):
                recover_until = candidate.end()
    return operands, pos


def payment_operands(text, aliases, *, approvals=False):
    """Read named holds or the subjects of asserted approvals using the same boundaries."""
    known = _alias_pattern(frozenset(aliases)) if aliases else None

    consumed = 0
    for directive in HOLD_LIST.finditer(text):
        if directive.start() < consumed or NEGATED_DIRECTIVE.search(text[:directive.start()]):
            continue
        if approvals and not directive["approval"]:
            continue
        operands, pos = operand_list(text, directive.end(), known, passive=directive["passive"])
        # A payment approval with a qualifier or an unresolved subject needs a
        # finance decision. Only a clear affirmative leaves eligibility intact.
        prefix = text[:directive.start()]
        asserted = directive["approval"] and AFFIRMATIVE_APPROVAL.fullmatch(prefix)
        if approvals:
            if not asserted:
                continue
        elif asserted:
            # The clerk's explicit command names the destination after the transfer.
            destination = APPROVAL_DESTINATION.match(text, pos)
            if END_OF_STATEMENT.match(text, destination.end() if destination else pos):
                continue
        if directive["passive"]:
            if STANDING_CONSENT.match(text, pos):
                continue
            if GIVEN_OR_LOOKED_UP.fullmatch(prefix) and END_OF_STATEMENT.match(text, pos):
                continue
        if operands:
            consumed = operands[-1].spans[-1][1]
        for operand in operands:
            for span in operand.spans:
                yield directive.start(), span


def reference_syntax(text, aliases):
    """Keep offsets while protecting opaque names and unseen list items from clause splitting."""
    chars = list(text)
    if aliases:
        # Punctuation inside a reference also occurs in non-directive correspondence.
        for match in _alias_pattern(frozenset(aliases)).finditer(text):
            chars[match.start():match.end()] = re.sub(r"[.!?;,\s]", "x", match[0])
    last_directive = last_end = None
    for directive, (start, end) in payment_operands(text, aliases):
        if directive == last_directive:
            # A semicolon or line break inside the list is not a sentence boundary.
            chars[last_end:start] = " " * (start - last_end)
        else:
            # Line wrapping, including a list heading, belongs to the first operand.
            chars[directive:start] = re.sub(r"[.\r\n]", " ", text[directive:start])
        # A parsed operand is opaque even when its entire spelling is "AND" or "APPLY".
        chars[start:end] = "x" * (end - start)
        last_directive, last_end = directive, end
    return clause_syntax("".join(chars))


def approval_predicates(syntax):
    for predicate in APPROVAL_PREDICATE.finditer(syntax):
        # A second predicate can share the written subject ("valid for A but
        # is void for B"). Without a first target, "null and void for A"
        # describes a single change of status.
        end = predicate.end()
        while continuation := CONTINUED_APPROVAL.match(syntax, end):
            subject_end = predicate.end("subject")
            if ((continuation["bare"] or "").lstrip(" ,;").lower() == "and"
                    and not COORDINATED_COMPLEMENT.search(syntax, subject_end, end)
                    and not DIRECT_COVERAGE.match(syntax, subject_end, end)):
                end = continuation.end()
                continue
            yield predicate, end
            predicate = continuation
            end = predicate.end()
        yield predicate, end


@dataclass
class CoverageRestriction:
    # None denotes the complaint's candidate transfers. A finite denial can
    # also name a transfer explicitly before it is linked to the complaint.
    denied: set[str] | None
    preserved: set[str]
    alternative: bool
    complete: bool

    def status(self, identity, in_scope):
        if identity & self.preserved:
            if self.alternative and (not self.complete or not self.preserved <= identity):
                return "not valid"
            return "valid"
        if (in_scope if self.denied is None else identity & self.denied):
            return "not valid"
        return None


def coverage_members(text, start, end, known):
    # Bound operand recovery to this side of the exception. Names mentioned
    # in another predicate or its condition cannot become members of this set.
    value = text[start:end].strip()
    operands, _ = operand_list(value, 0, known, recover_until=len(value))
    members = set()
    for operand in operands:
        named = {value[left:right].casefold() for left, right in operand.spans
                 if known.fullmatch(value, left, right) or UNSEEN_TRANSFER.fullmatch(value, left, right)}
        if named:
            members.update(named)
        elif operand.identified(value, known):
            members.update(value[left:right].casefold() for left, right in operand.spans)
    complete = bool(operands) and all(item.identified(value, known) for item in operands)
    return members, complete


def coverage_restrictions(text, syntax, known, conditional):
    predicates = list(approval_predicates(syntax))
    for i, (predicate, end) in enumerate(predicates):
        start = predicate.end("subject")
        exclusive = EXCLUSIVE_LINK.match(syntax, start, end)
        denial = DENIED_LINK.match(syntax, start, end)
        bound = end
        trailing = TRAILING_EXCLUSIVE.search(syntax, start, end)
        if trailing and not exclusive:
            exclusive = STANDING_LINK.match(syntax, start, end)
        if exclusive:
            allowed_start = exclusive.end()
            allowed_end = trailing.start() if trailing else end
            denied = None
        elif denial:
            universal = ALL_TRANSFERS.fullmatch(text[denial.end():end])
            allowed_start = allowed_end = end
            if i + 1 < len(predicates):
                following, following_end = predicates[i + 1]
                if following.re is CONTINUED_APPROVAL and following["exception"] and following.start() == end:
                    allowed_start, allowed_end = following.end("subject"), following_end
                    bound = following_end
            if not universal and bound == end:
                continue  # A simple named withdrawal already has a direct target.
            denied, complete = coverage_members(text, denial.end(), end, known)
            if universal or not complete:
                denied = None
        elif conditional and (standing := STANDING_LINK.match(syntax, start, end)) and ALL_TRANSFERS.fullmatch(
                syntax, standing.end(), end):
            # Every previously eligible candidate is subject to the condition.
            yield predicate.start(), end, CoverageRestriction(None, set(), False, True)
            continue
        else:
            continue
        preserved, complete = coverage_members(text, allowed_start, allowed_end, known)
        alternative = bool(re.search(r"\bor\b", syntax[allowed_start:allowed_end], re.I))
        yield predicate.start(), bound, CoverageRestriction(denied, preserved, alternative, complete)


def resolve_coverage_sets(text, syntax, known, candidate, conditional):
    # Render only the status of each affected identity. Standing consent does
    # not clear an independent hold: release still checks the original reply.
    for start, end, rule in reversed(list(coverage_restrictions(text, syntax, known, conditional))):
        # “Of A and B” explicitly bounds the universe, including on a thread
        # which also discussed C. Do not let the preamble become a reference dispute.
        domain = None
        preamble = TRANSFER_DOMAIN.search(syntax[:start])
        if preamble:
            listed, complete = coverage_members(text, preamble.start("names"), start, known)
            if listed and complete:
                domain, start = listed, preamble.start()
        if candidate:
            identities = [candidate(text[:start])]
        else:
            names = (domain or set()) | (rule.denied or set()) | rule.preserved
            identities = [(name, {name}, False) for name in sorted(names)]
        statements = []
        for name, aliases, in_scope in identities:
            if domain is not None:
                if not aliases & domain:
                    continue
                in_scope = True
            status = rule.status(aliases, in_scope)
            if conditional and status == "valid":
                status = "conditional"
            if status:
                statements.append(f'Approval for "{name}" is {status}')
        text = text[:start] + ". " + (". ".join(statements) or "Approval stands") + " " + text[end:]
    return text


def approval_syntax(text, aliases):
    syntax = condition_syntax(text, aliases)
    # Preserve offsets while protecting punctuation inside a reference label.
    return REFERENCE_LABEL.sub(lambda m: re.sub(r"[.:=#]", " ", m[0]), syntax)


def normalize_negative_lists(text, syntax):
    if not re.search(r"\bneither\b", syntax, re.I):
        return text
    # Recognize a comma before "nor" wherever an ordinary list permits "or".
    # Keep offsets and shield aliases, including a bank reference named NOR.
    # The second item can repeat the verb ("neither covers A nor covers B").
    # Parse both placements of "neither" as a denial with one operand list.
    def list_join(match):
        return " or" + " " * (len(match[0]) - 3)

    list_syntax = NEGATIVE_JOIN.sub(list_join, syntax)
    for predicate, end in reversed(list(approval_predicates(list_syntax))):
        start = predicate.end("subject")
        if link := NEGATIVE_LIST_LINK.match(syntax, start, end):
            for join in NEGATIVE_JOIN.finditer(syntax, link.end(), end):
                text = text[:join.start()] + list_join(join) + text[join.end():]
    return text


def operative_subject(syntax, start, end, continues):
    mentions = list(CONDITION_SUBJECT.finditer(syntax, start, end))
    for index, mention in enumerate(mentions):
        last = index + 1 == len(mentions)
        if mention["delimiter"] or (last and not continues):
            return mention
        # An approval mentioned in a verification step can be the object of
        # a record lookup, before the customer states the transfer it covers.
        limit = end if last else mentions[index + 1].start()
        if (not EMBEDDED_SUBJECT.search(syntax, start, mention.start())
                and APPROVAL_TARGET.search(syntax, mention.end(), limit)):
            return mention


def conditional_subjects(syntax):
    """Bind a chain of prerequisites to its consequence, up to the next independent instruction."""
    subjects = {}
    condition = next(leading_conditions(syntax), None)
    while condition:
        start = condition.start("intro")
        while True:
            boundary = CONDITION_BOUNDARY.search(syntax, condition.end())
            end = boundary.start() if boundary else len(syntax)
            continues = boundary is not None and boundary["intro"] is not None
            mention = operative_subject(syntax, condition.end(), end, continues)
            if mention:
                subjects[mention.end("subject")] = (start, mention.start("subject"))
            if not continues:
                condition = next(leading_conditions(syntax, boundary.end()), None) if boundary else None
                break
            # A completed instruction has its own scope. Otherwise retain
            # the entire chain, including transfers mentioned only for lookup.
            if mention:
                start = boundary.start("intro")
            condition = boundary
    return subjects


def prerequisite_scopes(syntax):
    scopes = list(conditional_subjects(syntax).values())
    for condition in leading_conditions(syntax):
        command = CONDITION_WITH_DIRECTIVE.match(syntax, condition.end())
        if command:
            scopes.append((condition.start("intro"), command.start("comma")))
    return scopes


def protect_prerequisite_fragments(text):
    """Keep an ambiguous full stop inside a prerequisite with its payment consequence."""
    relaxed = FRAGMENT_PERIOD.sub(" ", text)
    if relaxed == text:
        return text
    conditions = {m.start("intro"): m.end() for m in leading_conditions(text)}
    chars = list(text)
    for start, end in prerequisite_scopes(relaxed):
        if start not in conditions or text[start:end] == relaxed[start:end]:
            continue
        # Commas may introduce any number of evidence items. Preserve a sentence
        # break when the prerequisite already has a complete consequence there.
        if any(NONFINANCIAL_CONSEQUENCE.fullmatch(relaxed, conditions[start], stop.start())
               for stop in FRAGMENT_PERIOD.finditer(text, conditions[start], end)):
            continue
        chars[start:end] = relaxed[start:end]
    return "".join(chars)


def bind_conditional_notes(text, aliases):
    """Separate source notes from the condition governing a named approval or allocation command."""
    syntax = approval_syntax(text, aliases)
    notes = list(parenthetical_notes(syntax))
    if not notes:
        return text, False
    outer = list(syntax)
    for left, right in notes:
        outer[left:right] = " " * (right - left)
    outer = "".join(outer)
    scopes = prerequisite_scopes(outer)

    # Remove only notes inside a recognized prerequisite. Preserve a nested
    # withdrawal as a restriction at that point in the conversation.
    chars = list(text)
    holds = defaultdict(set)
    unresolved = False
    for left, right in notes:
        owner = max((start for start, end in scopes if start < left and right <= end), default=None)
        if owner is not None:
            targets, ambiguous = note_restrictions(text[left:right], aliases)
            holds[owner].update(targets)
            unresolved |= ambiguous
            chars[left - 1:right + 1] = " " * (right - left + 2)
    for start in sorted(holds, reverse=True):
        chars[start:start] = "".join(f'Hold "{name}". ' for name in sorted(holds[start]))
    return "".join(chars), unresolved


def approval_scope(text, aliases, candidate=None):
    """Bind named approval statuses and flag a contrast whose target remains unknown."""
    unresolved = False
    if aliases and "(" in text and CONDITION_START.search(text):
        text, unresolved = bind_conditional_notes(text, aliases)
    if not aliases or not CONSENT_NOUN.search(text):
        return text, unresolved
    known = _alias_pattern(frozenset(aliases))
    syntax = approval_syntax(text, aliases)
    normalized = normalize_negative_lists(text, syntax)
    if normalized != text:
        text = normalized
        syntax = approval_syntax(text, aliases)
    # Bind the entire qualified statement before folding it together with the
    # complaint history. A later coordinated status can share its subject.
    leading = conditional_subjects(syntax)
    if leading:
        end = None
        for predicate, clause_end in reversed(list(approval_predicates(syntax))):
            if end is None:
                end = clause_end
            if predicate.re is CONTINUED_APPROVAL:
                continue
            subject = leading.get(predicate.end("subject"))
            if subject:
                condition_start, start = subject
                prefix = text[:condition_start]
                lookup = (lambda suffix: candidate(prefix + suffix)) if candidate else None
                scoped, missing = bind_statuses(text[start:end], syntax[start:end], aliases, known, lookup,
                                                conditional=True)
                if scoped != text[start:end]:
                    text = prefix + scoped.rstrip() + " " + text[end:]
                unresolved |= missing
            end = None
        syntax = approval_syntax(text, aliases)
    scoped, missing = bind_statuses(text, syntax, aliases, known, candidate)
    return scoped, unresolved or missing


def bind_statuses(text, syntax, aliases, known, candidate, *, conditional=False):
    if SET_LANGUAGE.search(syntax):
        resolved = resolve_coverage_sets(text, syntax, known, candidate, conditional)
        if resolved != text:
            text, syntax = resolved, approval_syntax(resolved, aliases)
    unresolved = False
    # Work backwards so each match keeps its original offsets. Keep raw
    # correspondence for the separate affirmative confirmation check.
    for predicate, status_end in reversed(list(approval_predicates(syntax))):
        subject_end = predicate.end("subject")
        # "Valid for A but not B" also elides the second preposition.
        links = COORDINATED_COMPLEMENT if predicate.re is CONTINUED_APPROVAL else TRANSFER_COMPLEMENT
        exception = predicate.re is CONTINUED_APPROVAL and predicate["exception"]
        # In “all transfers except B”, B belongs only to the exception. Bind
        # it independently, including when the positive set has no named items.
        direct_pattern = OBJECT_SEPARATOR if exception else DIRECT_COVERAGE
        direct = direct_pattern.match(syntax, subject_end, status_end)
        complements = [direct] if direct else list(links.finditer(syntax, subject_end, status_end))
        if complements and (aside := CORROBORATION.match(text, status_end)):
            text = text[:status_end] + text[aside.end():]
        for index, link in enumerate(complements):
            if direct:
                status = " is not valid" if exception or direct["excluded"] else " is valid"
            else:
                status = text[subject_end:link.start()]
                if predicate.re is CONTINUED_APPROVAL and predicate["bare"]:
                    status = " is" + status
            # An unfamiliar label may precede a known transfer. Only recover its
            # name inside this complement, before a condition or another status.
            limit = complements[index + 1].start() if index + 1 < len(complements) else status_end
            operands, _ = operand_list(text, link.end(), known, recover_until=limit)
            if not operands:
                continue
            identified = [operand.identified(text, known) for operand in operands]
            if not any(identified):
                continue
            end = operands[-1].spans[-1][1]
            while end < len(text) and text[end] in "\"'”’)]":
                end += 1
            if not all(identified):
                # Keep the complete object of the exclusion when normalizing
                # a descriptive final item ("the other transfer we discussed").
                if status and not identified[-1]:
                    end = max(end, len(text[:status_end].rstrip()))
                standing = STANDING_CONSENT.fullmatch(status) if status else STANDING_CONSENT.match(text, end)
                unresolved |= conditional or not standing
            targets = text[link.end():end]
            if conditional and status != " is not valid":
                if not status and link[0].strip().lower() == "for":
                    standing = STANDING_CONSENT.match(text, end)
                    if not standing:
                        break  # An already qualified or withdrawn named approval.
                    end = standing.end()
                status = " is conditional"
            if predicate.re is CONTINUED_APPROVAL:
                end_previous = predicate.end("aside") if predicate["aside"] else predicate.start()
                prefix = text[:end_previous].rstrip() + ". Approval"
            elif not status and link[0].strip().lower() == "for":
                break  # A preposed target already has the canonical word order.
            else:
                prefix = text[:subject_end]
            text = prefix + " for " + targets + status + text[end:]
            break
        else:
            # The contrast withdraws authority, but its object could not be
            # identified. Keep the complaint's candidate transfers with finance.
            if complements and (direct or conditional or predicate.re is CONTINUED_APPROVAL):
                unresolved |= conditional or not STANDING_CONSENT.fullmatch(status)
    return text, unresolved


def bind_approval_targets(text, aliases):
    return approval_scope(text, aliases)[0]


def sentences(text, aliases):
    syntax = reference_syntax(text, aliases)
    if "\n" in syntax:
        # A line wrap between an approval and its status belongs to one statement.
        syntax = APPROVAL_STATEMENT.sub(lambda m: m[0].replace("\n", " "), syntax)
    for span in re.finditer(r"[^.!?;\n]+[.!?;]*", syntax):
        yield text[span.start():span.end()]


def clause_spans(text, aliases):
    syntax = reference_syntax(text, aliases)
    start = 0
    for boundary in DIRECTIVE_BREAK.finditer(syntax):
        yield start, text[start:boundary.start()]
        start = boundary.end()
    yield start, text[start:]


def substantive_clauses(text, aliases=()):
    return [clause for _, clause in clause_spans(text, aliases) if clause.strip()
            and not courtesy_text(clause)]


def next_transfer_context(previous, named, clause, *, payment_only=False):
    """Remember only for resolving a hold, never as affirmative posting consent."""
    switch = _SWITCH.fullmatch(clause)
    if switch and (any(switch["ref"].casefold() == ref.casefold() for ref in named)
                   or (switch["label"] and re.search(r"[-/\d]", switch["ref"]))):
        return named
    if not payment_only and _OTHER_TOPIC.search(clause):
        return named
    return previous | named


def withdrawal_targets(text, aliases, antecedents=(), *, payment_only=False):
    """Read references in the withdrawal directive separately from a new payment instruction."""
    text = join_payment_conditions(bind_approval_targets(text, aliases), aliases)
    targets = set()
    canonical = defaultdict(set)
    for alias in aliases:
        canonical[alias.casefold()].add(alias)
    previous = set(antecedents)
    for clause in substantive_clauses(text, aliases):
        antecedents = previous
        explicit = {a for a in aliases if mentioned(a, clause)}
        previous = next_transfer_context(antecedents, explicit, clause, payment_only=payment_only)
        scoped = set()
        for directive, (start, end) in payment_operands(clause, aliases):
            candidates = canonical.get(clause[start:end].casefold())
            if candidates:
                targets.update(candidates)
                scoped.add(directive)
        if payment_only and not re.search(r"\b(?:allocat\w*|transfers?|payments?|wires?|deposits?|funds|unapplied)\b", clause, re.I):
            continue
        instruction = withdrawal_instruction(WITHDRAWAL, clause)
        pronoun = withdrawal_instruction(PRONOUN_WITHDRAWAL, clause) if antecedents else None
        if pronoun and pronoun.start() not in scoped:
            targets.update(antecedents)
            if instruction and pronoun.start() == instruction.start():
                continue
        if not instruction:
            continue
        if instruction.start() in scoped:
            # The direct-object list above already scoped this instruction.
            continue
        # A customer can cancel a previously unknown transfer. Keep its name so
        # a different, proposed transfer cannot be mistaken for the canceled one.
        tail = clause[instruction.end():]
        intro = WITHDRAWN_REFERENCE.match(tail)
        if intro:
            tail = tail[intro.end():]
            label = REFERENCE_LABEL.match(tail)
            if label:
                tail = tail[label.end():]
            value = REFERENCE_VALUE.match(tail)
            if value:
                ref = next(s for s in value.groups() if s)
                if ref.casefold() not in {"my", "our", "the", "this", "that", "it", "invoice"}:
                    explicit.update(canonical.get(ref.casefold(), {ref}))
        if explicit:
            targets.update(explicit)
        elif antecedents and not SEPARATE_PAYMENT.search(clause) and (
            PAYMENT_PRONOUN.search(clause[instruction.start():])
            or (not tail.strip() and re.search(r"\b(?:payment|allocation|transfer)\b", instruction.group(), re.I))
        ):
            # A replacement named in the next directive is never the antecedent.
            # If the preceding clause named alternatives, keep those in finance review.
            targets.update(antecedents)
    return targets


def named_payment_references(finance, text, *, extra_aliases=()):
    """Return all named references and the subset the customer rejects or doubts."""
    aliases = {row[k] for row in finance for k in PAYMENT_ALIASES if row.get(k)}.union(extra_aliases)
    named = {alias for alias in aliases if mentioned(alias, text)}
    # People often omit the label in a follow-up ("WIRE-1 or UNKNOWN").
    # Anchor the pair to an imported alias so ordinary prose isn't a reference.
    recognized = {a.casefold() for a in named}
    for pair in EITHER_REFERENCE.finditer(text):
        left, right = pair.groups()
        if ((left.casefold() in recognized or right.casefold() in recognized)
                and not REQUEST_CLAUSE.match(text[pair.start("right"):])):
            named.update(ref for ref in (left, right) if ref.casefold() not in recognized)
    for ref in USE_INSTEAD.findall(text):
        if ref.casefold() not in recognized and ref.casefold() not in {"it", "this", "that", "one"}:
            named.add(ref)
    # A supplied reference may be absent from the imports. Keep its original spelling.
    known = {alias.casefold() for alias in named}
    for label in REFERENCE_LABEL.finditer(text):
        tail = text[label.end():]
        while True:
            value = REFERENCE_VALUE.match(tail)
            # An unreadable reference must also prevent fallback to another deposit.
            ref = next((s.strip().rstrip(".") for s in value.groups() if s), "") if value else ""
            if ref.casefold() not in known:
                named.add(ref or "(unspecified reference)")
            separator = NEXT_REFERENCE.match(tail, value.end()) if value else None
            if not separator:
                break
            tail = tail[separator.end():]
            if REQUEST_CLAUSE.match(tail):
                break
    # Strip payment labels for the scope check only. Keep the original
    # identifiers for evidence matching, including unknown references.
    scope_text = REFERENCE_LABEL.sub("", text)
    disputed = {ref for ref in named if disclaims_reference(ref, scope_text) or
                (scope_text != text and disclaims_reference(ref, text))}
    withdrawn = withdrawal_targets(text, named)
    return named | withdrawn, disputed | withdrawn


def confirms_payment(text, invoice, refs):
    """Require an affirmative identification. A mention or a question cannot lift a hold."""
    if not refs:
        return False
    token = "(?:" + "|".join(re.escape(ref) for ref in refs) + ")"
    bill = re.escape(invoice)
    label = r"(?:(?:the |our )?(?:(?:bank|payment|wire|transfer|remittance) )?(?:reference|ref)\s*[:#]?\s*)?"
    affirmation = (r"(?:(?:i|we) (?:have )?(?:verified|confirmed|confirm)|(?:please )?use|"
                   r"(?:the |our )?(?:correct|intended) (?:payment |bank |transfer )?reference is)\s+")
    # A negated cancellation adds no condition to an otherwise explicit confirmation.
    text = re.sub(r"(?<=[.!])\s+(?:please\s+)?(?:do not|don['’]t|never)\s+"
                  r"(?:cancel|hold|pause|stop)\s+it[.!]?$", "", text.strip(), flags=re.I)
    return bool(re.fullmatch(rf"(?:for {bill},\s*)?{affirmation}{label}[\"'“‘]?{token}[\"'”’]?"
                             rf"(?: (?:for|on) (?:invoice )?{bill})?\.?(?:\s+please use (?:this one|it)\.?)?",
                             text.strip(), re.I))


def withdraws_payment(text, aliases):
    for clause in sentences(text, aliases):
        instruction = withdrawal_instruction(WITHDRAWAL, clause)
        if not instruction:
            continue
        # A complaint may also contain a delivery or pricing confirmation.
        if (re.search(r"\b(?:delivery|shipment|receipt signature|price|pricing|discount)\b", clause, re.I)
                and not re.search(r"\b(?:allocat\w*|payment|transfer|deposit|wire|funds)\b", clause, re.I)):
            continue
        separate = SEPARATE_PAYMENT.search(clause)
        if separate and not any(mentioned(a, clause) for a in aliases):
            if separate.start() < instruction.start() or re.fullmatch(
                    r"\s*(?:(?:a|the|my|our)\s+)?", clause[instruction.end():separate.start()], re.I):
                continue
        return True
    return False


def challenges_payment(text, aliases, named, disputed):
    if disputed & aliases or withdraws_payment(text, aliases):
        return True
    active = named - disputed
    if not active - aliases:
        return False  # Several names can identify the same verified transfer.
    if named.isdisjoint(aliases):
        # A second payment on this invoice can have its own claim. Only treat it
        # separately when the customer introduces it before the named references.
        relevant = [c for c in sentences(text, named) if any(mentioned(ref, c) for ref in active)]
        if relevant and all((m := SEPARATE_PAYMENT.search(c)) and
                            not any(mentioned(ref, c[:m.start()]) for ref in active)
                            for c in relevant):
            return False
    # A conflicting live reference is enough to lose certainty about this claim.
    # Do not require a particular correction phrase before holding the transfer.
    return True


_INVOICE_ID = re.compile(r"\bINV-[\w-]+", re.I)
_UNCERTAIN_INVOICE = re.compile(r"\b(?:if|whether|maybe|perhaps|possibly|unsure|might|could be)\b", re.I)
_SWITCH_INVOICE = re.compile(
    r"^\s*(?:correction\s*[:,]\s*)?(?:for|regarding|(?:i|we)\s+(?:now\s+)?mean|"
    r"(?:i am|we are) referring to|(?:please )?switch to|this (?:payment )?is for)\s+(?:invoice\s+)?", re.I)


def invoice_segments(text, invoices, invoice, aliases):
    """Yield (clause, hold_only). None marks a definite switch to another invoice."""
    ids = set(_INVOICE_ID.findall(text)) | {i for i in invoices if mentioned(i, text)}
    if not ids or ({i.casefold() for i in ids} == {invoice.casefold()}
                   and not disclaims_reference(invoice, text)):
        yield text, False
        return
    active = True
    for clause in sentences(text, aliases):
        mentions = {i.casefold() for i in ids if mentioned(i, clause)}
        if mentions:
            affirmed = {i for i in mentions if not disclaims_reference(i, clause)}
            if not affirmed or clause.rstrip().endswith("?") or _UNCERTAIN_INVOICE.search(clause):
                # A denial/question is neither a new binding nor permission.
                # Do not erase a previous payment just because it mentions a bill.
                yield clause, True
                continue
            if invoice.casefold() not in affirmed:
                # A bare foreign identifier is not sufficient to change scope.
                intro = _SWITCH_INVOICE.match(clause)
                switch = intro and any(re.match(re.escape(i) + r"(?![\w-])", clause[intro.end():], re.I)
                                       for i in affirmed)
                if switch and len(affirmed) == 1:
                    active = False
                    yield None, False
                else:
                    yield clause, True
                continue
            if len(affirmed) != 1:
                yield clause, True
                continue
            active = True
        if active:
            yield clause.strip(), False


def for_invoice(text, invoices, invoice, aliases=()):
    text = join_payment_conditions(bind_approval_targets(text, aliases), set(aliases) | invoices)
    return " ".join(part for part, hold_only in invoice_segments(text, invoices, invoice, aliases) if part and not hold_only)


def transfer_references(inventory, invoice, transfer):
    """Resolve names at receipt time. Reusing a bank label cannot move an old hold."""
    @lru_cache(maxsize=32)
    def vocabulary(epoch):
        finance = inventory.finance_at(epoch)
        _, family = payment_family(finance, invoice, transfer)
        if not any(row.get("transfer_id") == transfer for row in family):
            family = []
        aliases = {row[k] for row in family for k in PAYMENT_ALIASES if row.get(k)}
        present = {row[k] for row in finance for k in PAYMENT_ALIASES if row.get(k)}
        return finance, aliases, present

    # A withdrawal can arrive before its finance evidence. Resolve a new name at
    # its first verified mapping. Never use later evidence to grant permission.
    first_seen = {}
    for received, _, _, row in inventory.finance_versions:
        for key in PAYMENT_ALIASES:
            if row.get(key):
                first_seen.setdefault(row[key], received)

    @lru_cache(maxsize=128)
    def first_transfer(ref, since):
        for received in dict.fromkeys([since] + [t for t in inventory.finance_times if t > since]):
            finance = inventory.finance_at(inventory.finance_epoch(received))
            _, family = payment_family(finance, invoice, ref)
            ids = {f["transfer_id"] for f in family if f.get("transfer_id")}
            if ids:
                return ids == {transfer}
            # Do not move an old reference to a different invoice or transfer.
            if any((f.get("invoice") not in (None, "", invoice) or
                    f.get("transfer_id") not in (None, "", transfer)) and
                   any(f.get(k) == ref for k in PAYMENT_ALIASES) for f in finance):
                break
        return False

    @lru_cache(maxsize=128)
    def later_names(text, received):
        # Only later evidence for this identity may help interpret an earlier hold.
        # An unrelated import must not change how an already received instruction is read.
        return {ref for ref, first in first_seen.items() if received is not None and
                first > received and mentioned(ref, text) and first_transfer(ref, first)}

    def reference_names(text, received):
        _, _, present = vocabulary(inventory.finance_epoch(received))
        return present | later_names(text, received)

    def at_message(text, received):
        finance, verified, present = vocabulary(inventory.finance_epoch(received))
        new_names = later_names(text, received)
        named, disputed = named_payment_references(finance, text, extra_aliases=new_names)
        # A bank row may already exist while its invoice advice is still missing.
        later = {ref for ref in ((new_names | present) & named) - verified if received is not None and
                 first_transfer(ref, max(received, first_seen[ref]))}
        return verified, verified | later, named, disputed

    return at_message, reference_names


def linked_reference_disputed(db, scope, issue, inventory, linked):
    """Fold stored customer messages for this verified identity, separately for each parent."""
    transfer = next(row["transfer_id"] for row in linked if row.get("transfer_id"))
    invoice = issue["invoice"]
    invoices = {inv for inv,_ in inventory.bills}
    at_message, reference_names = transfer_references(inventory, invoice, transfer)
    pending = set()
    # Intake publishes findings inside the same transaction, just before writing
    # the newest message's receipt. Process that message after the receipted ones.
    # A clerk may later edit the issue split. Its recorded finding still ties
    # the original complaint to the transfer until that customer reconciles it.
    messages = db.exec_driver_sql("""WITH identity AS (
          SELECT w,a,id FROM issue WHERE w=? AND a=? AND invoice=? AND coverage=?
          AND category='payment' AND provisional=0
        ), parents AS (
          SELECT c.w,c.a,c.complaint FROM complaint_issue c JOIN identity i ON (c.w,c.a,c.issue)=(i.w,i.a,i.id)
          UNION
          SELECT f.w,f.a,f.complaint FROM delivery_finding f JOIN identity i ON (f.w,f.a,f.issue)=(i.w,i.a,i.id)
        )
        SELECT m.complaint,m.body,c.complaint IS NOT NULL,r.received FROM message m
        LEFT JOIN parents c ON (m.w,m.a,m.complaint)=(c.w,c.a,c.complaint)
        LEFT JOIN intake_receipt r ON (r.w,r.a,r.complaint,r.message)=(m.w,m.a,m.complaint,m.id)
        WHERE m.w=? AND m.a=? AND m.sender='customer'
        ORDER BY m.complaint,r.message IS NULL,json_extract(r.receipt,'$.facts_revision'),r.received,m.id""",
        (*scope, invoice, issue["coverage"], *scope))
    prior_case, antecedents, payment_focus = None, set(), set()

    outstanding_approvals = set()
    # An unidentifiable exclusion can refer to an earlier approval in the
    # same complaint, even after another transfer became the current subject.
    approved_cases = set()

    def read_approvals(case, message, names, received):
        if case not in outstanding_approvals and not any(m["approval"] for m in HOLD_LIST.finditer(message)):
            return
        for sentence in sentences(message, names):
            start = 0
            for offset, clause in clause_spans(sentence, names):
                # Only a new approval replaces the subject. Look up its operands
                # at receipt time. An enquiry has no effect on outstanding consent.
                spans = [span for _, span in payment_operands(clause, names, approvals=True)]
                if not spans:
                    continue
                # A qualification after this directive belongs to its new subjects.
                # Inspect the preceding text first, retaining the directive in a
                # preposed condition ("If finance confirms, I approve B").
                if case in outstanding_approvals and offset > start and qualifies_previous_approval(
                        sentence[start:], names, offset - start):
                    pending.add(case)
                operands = {clause[left:right].casefold() for left, right in spans}
                _, aliases, _, _ = at_message(clause, received)
                if any(alias.casefold() in operands for alias in aliases):
                    outstanding_approvals.add(case)
                    approved_cases.add(case)
                else:
                    outstanding_approvals.discard(case)
                start = offset + spans[-1][1]
            if case in outstanding_approvals and qualifies_previous_approval(sentence[start:], names):
                pending.add(case)

    def transfer_segments():
        for case, message, parent, received in messages:
            mentioned_invoices = set(_INVOICE_ID.findall(message)) | {i for i in invoices if mentioned(i, message)}
            names = reference_names(message, received)
            identifiers = names | mentioned_invoices

            def candidate(prefix):
                verified, _, _, _ = at_message("", received)
                identity = {name.casefold() for name in verified}
                in_scope = parent or case in approved_cases or any(
                    clause[left:right].casefold() in identity
                    for sentence in sentences(prefix, identifiers)
                    for _, clause in clause_spans(sentence, identifiers)
                    for _, (left, right) in payment_operands(clause, identifiers, approvals=True))
                return transfer, identity, in_scope

            scoped, unresolved = approval_scope(message, names, candidate)
            read_approvals(case, scoped, identifiers, received)
            joined = join_payment_conditions(scoped, identifiers)
            for text, restriction_only in transfer_correspondence(joined, mentioned_invoices):
                parts = ((text, True),) if restriction_only else invoice_segments(text, invoices, invoice, names)
                for part, hold_only in parts:
                    if unresolved and case in approved_cases and part and (part == joined or approval_scope(part, names)[1]):
                        pending.add(case)
                    yield case, message, part, hold_only, parent, received
    for case, message, body, hold_only, linked_parent, received in transfer_segments():
        previous = antecedents if case == prior_case else set()
        # A change to the discussion topic can change the referent of "it".
        # It cannot discard the payment identity for an explicit cancellation
        # of "that transfer" on the same complaint and invoice.
        previous_payment = payment_focus if case == prior_case else set()
        prior_case, antecedents, payment_focus = case, set(), set()
        if body is None:
            continue
        if hold_only:
            antecedents, payment_focus = previous, previous_payment
            _, aliases, named, _ = at_message(body, received)
            targets = withdrawal_targets(body, named, previous_payment, payment_only=True)
            # An explicit transfer can be withdrawn in the first message of a complaint.
            if targets & (aliases | previous_payment):
                pending.add(case)
            continue
        clauses = substantive_clauses(body, reference_names(body, received))
        if not clauses:
            antecedents = previous
            payment_focus = previous_payment
            continue
        text = body
        verified, aliases, named, disputed = at_message(text, received)
        explicit_invoice = mentioned(invoice, text)
        inherited = previous and withdrawal_targets(text, named, previous) & previous
        if previous_payment and not inherited:
            inherited = withdrawal_targets(text, named, previous_payment, payment_only=True) & previous_payment
        if explicit_invoice or linked_parent or previous_payment or previous:
            focus = previous
            scoped = previous_payment
            for clause in clauses:
                refs = {r for r in named if mentioned(r, clause)}
                focus = next_transfer_context(focus, refs, clause)
                scoped = next_transfer_context(scoped, refs, clause, payment_only=True)
            antecedents = focus & aliases
            payment_focus = scoped & aliases
        if not linked_parent and not (inherited or
                ((case in pending or explicit_invoice) and named & aliases)):
            # A named withdrawal can arrive before the customer mentions an invoice.
            if named & aliases and withdrawal_targets(text, named, payment_only=True) & aliases:
                pending.add(case)
            continue
        if inherited or (linked_parent and challenges_payment(text, aliases, named, disputed)) or (
            not linked_parent and named & aliases and (
                disputed & aliases or (named <= aliases and not USE_INSTEAD.search(text)
                                       and withdraws_payment(text, aliases))
            )
        ):
            pending.add(case)
        # A clause can identify a withdrawal. Only the complete message can release it.
        elif case in pending and not disputed and named <= verified and confirms_payment(message, invoice, named):
            pending.remove(case)
            outstanding_approvals.discard(case)
    return bool(pending)
