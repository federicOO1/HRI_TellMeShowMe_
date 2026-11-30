from hrai_social.reasoning.intents import Intent, IntentKind, ObjectRef, object_ref, parse
from hrai_social.reasoning.resolver import Resolution, narrow, resolve

# The dialogue manager uses the coaching package, which uses intents and resolver from
# here: it is imported lazily to keep the import graph acyclic.
_LAZY = {"DialogueManager", "Reply", "State"}


def __getattr__(name: str):
    if name in _LAZY:
        from hrai_social.reasoning import dialogue
        return getattr(dialogue, name)
    raise AttributeError(f"module 'hrai_social.reasoning' has no attribute {name!r}")


__all__ = [
    "DialogueManager",
    "Reply",
    "State",
    "Intent",
    "IntentKind",
    "ObjectRef",
    "object_ref",
    "parse",
    "Resolution",
    "narrow",
    "resolve",
]
