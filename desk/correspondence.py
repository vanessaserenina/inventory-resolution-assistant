"""Shared recognition of courtesy-only customer correspondence."""
import re


_COURTESY = re.compile(
    r"(?:(?:many thanks|thanks|thank you)(?: (?:very much|so much|in advance))?"
    r"(?: for (?:the |your )?(?:update|help|explanation))?|(?:best |kind )?regards)[,.! ]*")


def courtesy_text(text):
    return bool(_COURTESY.fullmatch(" ".join(text.casefold().split())))
