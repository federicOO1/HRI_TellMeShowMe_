"""Negotiation after a refusal: the state of one negotiation and what the robot says.

The flow (in DialogueManager): a person's restriction forbids the request -> the robot
explains, then offers an allowed substitute with its evidence -> yes: it brings or makes
it; no: the next offer (at most two); after the last one, or if the person insists on the
forbidden object, it holds firm once, kindly, and stops offering (no nagging).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from hrai_social.knowledge.alternatives import Offer
from hrai_social.models import User

_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


@dataclass
class Negotiation:
    obj: str                 # the refused object
    refused: str             # how the robot names it: "the cookies"
    recipient: str           # who the object was for
    restricted: str          # whose restriction forbids it
    offers: list[Offer]
    index: int = 0           # the offer on the table
    declined: list[str] = field(default_factory=list)

    @property
    def current(self) -> Offer:
        return self.offers[self.index]

    @property
    def first(self) -> Offer:
        return self.offers[0]


def _ordinal(n: int) -> str:
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def when(moment: datetime, today: date) -> str:
    days = (today - moment.date()).days
    if days == 0:
        return "earlier today"
    if days == 1:
        return "yesterday"
    if 1 < days < 7:
        return f"on {_DAYS[moment.weekday()]}"
    return f"on the {_ordinal(moment.day)} of {_MONTHS[moment.month - 1]}"


def _first_name(user: User) -> str:
    return user.name.split()[0]


def offer_text(offer: Offer, listener: User, recipient: User, today: date,
               then: bool = False) -> str:
    """'Shall I bring you the almonds instead? You had the almonds on the 26th of November.'"""
    you = listener.user_id == recipient.user_id
    to = "you" if you else _first_name(recipient)
    verb = "make" if offer.procedure else "bring"
    parts = [f"{'Then shall' if then else 'Shall'} I {verb} {to} {offer.phrase} instead?"]
    if offer.source == "history" and offer.last is not None:
        who = "You" if you else _first_name(recipient)
        last = offer.phrase.split()[-1]
        them = "them" if last.endswith("s") and not last.endswith("ss") else "it"
        parts.append(f"{who} had {them} {when(offer.last, today)}.")
    elif offer.source == "similar_people" and offer.share:
        parts.append(f"{round(offer.share * 10)} in 10 {offer.similar} choose that.")
    if listener.is_child and offer.fact:
        parts.append(f"Fun fact: {offer.fact}")
    return " ".join(parts)


def accepted_text(offer: Offer, listener: User, recipient: User) -> str:
    if not offer.procedure:
        return "Good choice."
    to = "you" if listener.user_id == recipient.user_id else _first_name(recipient)
    return f"Good, I'll make {to} {offer.phrase}."


def hold_firm_text(neg: Negotiation, listener: User, recipient: User,
                   insisted: bool) -> str:
    """Said once, when the offers are over or the person insists on the forbidden object."""
    to = "you" if listener.user_id == recipient.user_id else _first_name(recipient)
    first = neg.first.phrase
    if insisted:
        return (f"I'm sorry, {_first_name(listener)}, I really can't bring {to} {neg.refused}. "
                f"If you change your mind, just ask me for {first}.")
    return f"All right. If you change your mind, just ask me for {first}."
