#!/usr/bin/env python3
"""Figures for the report, generated from the code and its data (no number typed by hand).

    cd exchange/hrai_social
    .venv/bin/python ../../docs/figures/make_figures.py          # all figures -> docs/figures/
    .venv/bin/python ../../docs/figures/make_figures.py trust    # only some (names below)

Each figure is written as PNG (drafts, slides) and PDF (vector, for the report).
Needs matplotlib (in requirements-dev.txt). The home layout (home_layout.png) is drawn by
exchange/simulation/tools/plot_home_layout.py and is not touched here.
"""
from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
sys.path.insert(0, str(ROOT / "exchange" / "hrai_social"))

from hrai_social.knowledge import RuleLayer  # noqa: E402
from hrai_social.memory import LEGACY_TRUST, Memory, TrustParams  # noqa: E402
from hrai_social.perception import Evidence, SpeakerIdentifier, location_evidence  # noqa: E402
from hrai_social.reasoning.dialogue import DialogueManager  # noqa: E402
from hrai_social.robot_api import MockRobot  # noqa: E402
from hrai_social.scenario import LUCA, NONNA, build_history, build_norms, build_users, build_world  # noqa: E402
from hrai_social.tablet import TabletSession  # noqa: E402
from hrai_social.validation import gating, speaker  # noqa: E402

# One palette for every figure (same as the explainer page)
INK, MUTE, LINE = "#14181f", "#5b6472", "#c9ced6"
ROBOT, NONNA_C, LUCA_C, CORAL, SLATE = "#1f6fd1", "#a23b72", "#1f8a5b", "#e5482d", "#10212b"
DEV_FILL, DEV_EDGE = "#dcefe4", "#1f8a5b"
REUSE_FILL, REUSE_EDGE = "#eceef1", "#8a94a3"
BLOCK_FILL = "#ffffff"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": LINE,
                     "axes.labelcolor": INK, "xtick.color": MUTE, "ytick.color": MUTE,
                     "axes.spines.top": False, "axes.spines.right": False})


def save(fig, name: str) -> None:
    for ext in ("png", "pdf"):
        fig.savefig(OUT / f"{name}.{ext}", dpi=200 if ext == "png" else None, bbox_inches="tight")
    plt.close(fig)
    print(f"  {name}.png / .pdf")


def box(ax, x, y, w, h, text="", fill=BLOCK_FILL, edge=INK, lw=1.2, size=10, weight="normal",
        color=INK, dashed=False, radius=0.08, align="center"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={radius}",
                                fc=fill, ec=edge, lw=lw, ls="--" if dashed else "-"))
    if text:
        tx = x + w / 2 if align == "center" else x + 0.12
        ax.text(tx, y + h / 2, text, ha=align, va="center", fontsize=size, weight=weight, color=color,
                linespacing=1.25)


def arrow(ax, a, b, color=INK, lw=1.4, both=False, rad=0.0, style="-|>"):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle=("<|-|>" if both else style), mutation_scale=12,
                                 color=color, lw=lw, connectionstyle=f"arc3,rad={rad}",
                                 shrinkA=2, shrinkB=2))


def canvas(w, h, xmax, ymax):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, xmax)
    ax.set_ylim(0, ymax)
    ax.axis("off")
    return fig, ax


# --- 1. functional architecture (slide 10) ---------------------------------------------------

def fig_architecture() -> None:
    fig, ax = canvas(13, 8.2, 14, 9)
    DEV, REUSE, OPT = "dev", "reuse", "opt"

    def block(x, y, w, h, title, items, cols):
        box(ax, x, y, w, h, fill=BLOCK_FILL, edge=INK, lw=1.4)
        ax.text(x + 0.15, y + h - 0.22, title, ha="left", va="center", fontsize=11, weight="bold")
        rows = (len(items) + cols - 1) // cols
        gap, top = 0.1, 0.45
        iw = (w - 0.2 - gap * (cols - 1)) / cols
        ih = (h - top - 0.12 - gap * (rows - 1)) / rows
        for i, (label, kind) in enumerate(items):
            r, c = divmod(i, cols)
            ix, iy = x + 0.1 + c * (iw + gap), y + h - top - (r + 1) * ih - r * gap
            fill, edge = (DEV_FILL, DEV_EDGE) if kind == DEV else (REUSE_FILL, REUSE_EDGE)
            box(ax, ix, iy, iw, ih, label, fill=fill, edge=edge, lw=1, size=8.6, dashed=kind == OPT,
                radius=0.05)
        return (x, y, w, h)

    # the person
    ax.add_patch(plt.Circle((0.75, 5.2), 0.28, color=SLATE))
    ax.add_patch(FancyBboxPatch((0.43, 3.5), 0.64, 1.35, boxstyle="round,pad=0,rounding_size=0.25", color=SLATE))
    ax.text(0.75, 3.2, "Nonna\nLuca", ha="center", va="top", fontsize=10, weight="bold")

    per = block(1.8, 5.9, 4.4, 2.9, "Social signal perception", [
        ("Tablet: typed speech", DEV), ("Speaker identification\nvoice · face · location", DEV),
        ("Social signals\napprove · reject · stop", DEV), ("Whisper ASR\n(optional)", OPT)], 2)
    gen = block(1.8, 0.3, 4.4, 2.9, "Social signal generation", [
        ("say: text + voice", DEV), ("Piper / macOS say", REUSE),
        ("Preview card +\nplan shown in RViz", DEV), ("look_at · notify", DEV)], 2)
    rea = block(6.8, 2.45, 3.3, 4.1, "Social reasoning", [
        ("Dialogue manager\nintents EN/IT, references", DEV), ("Rule layer\nnorms override everything", DEV),
        ("Preview gating\ntrust × risk", DEV), ("Coaching\nroutines taught step by step", DEV),
        ("LLM parser (optional)", OPT)], 1)
    right = [("Memory", [("Episodic + procedural\n(SQLite)", DEV)]),
             ("Mental models", [("User profiles: trust,\npreferences, restrictions", DEV)]),
             ("Knowledge", [("Properties, derivations,\ngeneral + family norms", DEV)]),
             ("Surrounding model", [("Places, objects,\npeople", DEV), ("Gazebo\nposes", REUSE)]),
             ("Robot primitives", [("navigate · pick\nplace · handover", DEV),
                                   ("Nav2 · MoveIt 2\nGazebo · TIAGo", REUSE)])]
    rblocks, y = [], 7.25
    for title, items in right:
        rblocks.append(block(10.55, y, 3.4, 1.5, title, items, len(items)))
        y -= 1.72

    # flows
    arrow(ax, (1.1, 4.9), (per[0], per[1] + 0.9), rad=-0.2)
    arrow(ax, (per[0] + per[2], per[1] + 0.5), (rea[0] + rea[2] - 0.5, rea[1] + rea[3]), rad=-0.25)
    arrow(ax, (rea[0] + 0.8, rea[1]), (gen[0] + gen[2] - 0.6, gen[1] + gen[3]), rad=0.15)
    arrow(ax, (gen[0], gen[1] + 1.6), (1.12, 3.9), rad=-0.25)
    for (x, yb, w, h) in rblocks:
        arrow(ax, (rea[0] + rea[2], rea[1] + rea[3] / 2), (x, yb + h / 2), both=True, color=ROBOT, lw=1.2)

    # legend
    lx, ly = 6.8, 1.35
    box(ax, lx, ly, 0.45, 0.32, fill=DEV_FILL, edge=DEV_EDGE, lw=1, radius=0.04)
    ax.text(lx + 0.6, ly + 0.16, "developed in this project", va="center", fontsize=9)
    box(ax, lx, ly - 0.45, 0.45, 0.32, fill=REUSE_FILL, edge=REUSE_EDGE, lw=1, radius=0.04)
    ax.text(lx + 0.6, ly - 0.29, "existing, integrated", va="center", fontsize=9)
    box(ax, lx, ly - 0.9, 0.45, 0.32, fill=REUSE_FILL, edge=REUSE_EDGE, lw=1, radius=0.04, dashed=True)
    ax.text(lx + 0.6, ly - 0.74, "optional", va="center", fontsize=9)
    save(fig, "fig_architecture")


# --- 2. representation: general vs. this family --------------------------------------------

def fig_representation() -> None:
    p = TrustParams()
    rows = [
        ("Surrounding model",
         "Places with room and approach pose (x, y, yaw); objects with category, nested location "
         "(mug on tray in gripper), state and owner; people and where they are",
         "The flat of home.world: kitchen table and counter, armchair, dock; the blue mug belongs to Nonna"),
        ("Knowledge",
         "Properties (knife: sharp, pill box: medicine); derivation from state (mug or teapot filled → hot); "
         "default grasp per property (hot → handle)",
         "The teapot starts full; a filled mug is something only Nonna can tell the robot"),
        ("Norms",
         "No sharp objects or medicine to children; ask before taking someone else's object; only its "
         "owner changes a routine",
         "Nonna eats no sugary food; tea not before 16:00 (asks for confirmation)"),
        ("User models",
         "Age, trust in [0, 1], verbosity, preferences, restrictions; who is speaking, with a confidence",
         "Nonna 78, trust 0.30, wants explanations, her mug is the blue one; Luca 10, trust 0.80, brief"),
        ("Trust update",
         f"approval +{p.approval:.2f}, correction (context) −{p.correction:.2f}, "
         f"rejection (wrong proposal) −{p.rejection:.2f}, stop −{p.interruption:.2f}; "
         f"explicit statements ±{p.explicit:.2f}",
         "Starting trust from each profile; personal preferences learned (Nonna: mugs by the handle)"),
        ("Episodic memory",
         "Events (time, who, request, action, outcome, feedback); habits only when there is a clear majority",
         "A week of history: blue mug three times for Nonna, bowl twice for Luca, knife refused"),
        ("Procedural memory",
         "Named steps over the primitives, owner, author, recall phrases, who may run it",
         "\"Nonna's tea\", taught by Luca, owned by Nonna, recalled by \"the usual tea\" / \"il solito tè\""),
    ]
    fig, ax = canvas(13, 8.6, 13, 9.6)
    xs, ws = (0.0, 2.25, 7.75), (2.2, 5.45, 5.25)
    ax.text(xs[1] + 0.1, 9.25, "General part (any home)", fontsize=12, weight="bold", color=ROBOT)
    ax.text(xs[2] + 0.1, 9.25, "Task-specific part (this family)", fontsize=12, weight="bold", color=NONNA_C)
    rh, y = 1.25, 8.95
    for name, gen_txt, fam_txt in rows:
        y -= rh
        box(ax, xs[0], y + 0.05, ws[0], rh - 0.1, name, fill=SLATE, edge=SLATE, color="white", weight="bold",
            size=10, radius=0.05)
        for i, txt in ((1, gen_txt), (2, fam_txt)):
            fill, edge = ("#eaf2fc", ROBOT) if i == 1 else ("#f7e9f1", NONNA_C)
            box(ax, xs[i], y + 0.05, ws[i], rh - 0.1, fill=fill, edge=edge, lw=1, radius=0.05)
            ax.text(xs[i] + 0.12, y + rh / 2, "\n".join(textwrap.wrap(txt, 64 if i == 1 else 60)),
                    va="center", ha="left", fontsize=8.8, linespacing=1.3)
    save(fig, "fig_representation")


# --- 3. the route of a sentence -----------------------------------------------------------

def _trace(text: str, who: str) -> list[str]:
    memory = Memory.open(seed_users=build_users().values())
    for ep in build_history():
        memory.episodes.add(ep)
    dm = DialogueManager(MockRobot(build_world(), seed=0), memory,
                         RuleLayer(memory.profiles.users, build_norms()))
    reply = dm.hear(text, who)
    memory.close()
    return reply.events + [f"says: {s}" for s in reply.said]


def fig_pipeline() -> None:
    stations = ["1  Who is speaking", "2  What do they mean", "3  Is it allowed",
                "4  Ask or just do", "5  Remember / act"]
    lanes = [("Nonna: \"Bring me my mug\"", NONNA, "Bring me my mug"),
             ("Luca: \"Give me the knife\"", LUCA, "Give me the knife"),
             ("Luca: \"Give me the bowl\"", LUCA, "Give me the bowl")]
    fig, ax = canvas(13.5, 6.4, 15, 7.4)
    sx = [2.9 + i * 2.45 for i in range(5)]
    for x, name in zip(sx, stations):
        box(ax, x - 1.18, 6.55, 2.36, 0.6, name, fill=SLATE, edge=SLATE, color="white", weight="bold", size=9)
    for li, (label, who, text) in enumerate(lanes):
        y = 5.2 - li * 1.95
        ev = _trace(text, who)
        cells = [
            next((e.replace("speaker: ", "") + " (identified)" for e in ev if e.startswith("speaker")), ""),
            next((e.split("->")[1].strip() if "->" in e else e for e in ev if e.startswith("reference")), ""),
            next((e.replace("rule layer on handover: ", "") for e in ev if e.startswith("rule layer")), ""),
            next((e.replace("gate: ", "") for e in ev if e.startswith("gate")), ""),
            next((e.replace("says: ", "") for e in reversed(ev) if e.startswith("says")), ""),
        ]
        denied = cells[2].startswith("deny")
        ax.text(0.1, y + 0.45, label, fontsize=10, weight="bold", color=NONNA_C if who == NONNA else LUCA_C)
        ax.plot([sx[0] - 1.1, sx[-1] + 1.1], [y, y], color=LINE, lw=6, solid_capstyle="round", zorder=0)
        for i, (x, txt) in enumerate(zip(sx, cells)):
            stopped = denied and i >= 3
            if stopped and i == 3:
                txt = "stops here"
            if stopped and i == 4:
                txt = cells[4]
            col = CORAL if (denied and i in (2, 3)) else ROBOT
            ax.add_patch(plt.Circle((x, y), 0.16, color=col, zorder=3))
            ax.text(x, y - 0.32, "\n".join(textwrap.wrap(txt, 30)[:4]), ha="center", va="top", fontsize=8,
                    color=CORAL if (denied and i == 2) else INK)
    ax.text(0.1, 0.05, "Generated from the dialogue manager on the mock robot, with the family's history.",
            fontsize=8.5, color=MUTE)
    save(fig, "fig_pipeline")


# --- 4. preview and consent: state machine --------------------------------------------------

def fig_state_machine() -> None:
    fig, ax = canvas(13.5, 6.6, 15, 8.2)
    ax.set_ylim(-1.3, 8.0)
    S = {"REQUEST": (0.0, 3.0), "RULE LAYER": (2.1, 3.0), "PLAN": (4.2, 3.0), "GATE": (6.3, 3.0),
         "NARRATE": (8.6, 5.0), "EXECUTE": (11.0, 5.0), "DONE": (13.35, 5.0), "FAILED": (13.35, 6.5),
         "PREVIEW\nshown": (8.6, 1.2), "WAIT\nCONSENT": (11.0, 1.2), "CANCELLED": (13.35, 2.7),
         "REPLAN": (8.6, -0.9), "ASK HELP": (13.35, -0.9), "REFUSED": (2.1, 5.2)}
    W, H = 1.5, 0.78
    colors = {"REFUSED": CORAL, "CANCELLED": MUTE, "ASK HELP": MUTE, "FAILED": CORAL, "DONE": LUCA_C}
    for name, (x, y) in S.items():
        c = colors.get(name)
        box(ax, x, y, W, H, name, fill=c or "#eaf2fc", edge=c or ROBOT, color="white" if c else INK,
            weight="bold", size=8.8)

    def P(n, dx, dy):
        return (S[n][0] + W * dx, S[n][1] + H * dy)

    def e(a, ap, b, bp, label="", at=None, color=INK, rad=0.0, ha="center"):
        arrow(ax, P(a, *ap), P(b, *bp), rad=rad, color=color)
        if label:
            ax.text(*at, label, ha=ha, va="center", fontsize=8.2, color=color, linespacing=1.2)

    R, L, T, B, C = (1, .5), (0, .5), (.5, 1), (.5, 0), (.5, .5)
    e("REQUEST", R, "RULE LAYER", L)
    e("RULE LAYER", R, "PLAN", L, "allow /\nconfirm", (3.9, 4.25))
    e("RULE LAYER", T, "REFUSED", B, "deny,\nwith the reason", (2.7, 4.5), color=CORAL, ha="right")
    e("PLAN", R, "GATE", L, "plan before\nmoving", (6.0, 4.25))
    e("GATE", (.8, 1), "NARRATE", L, "high trust and\nnothing risky", (7.0, 4.85), ha="right")
    e("GATE", (.8, 0), "PREVIEW\nshown", L, "low trust, a risk,\nor a norm asks", (7.0, 2.0), ha="right")
    e("NARRATE", R, "EXECUTE", L)
    e("PREVIEW\nshown", R, "WAIT\nCONSENT", L)
    e("WAIT\nCONSENT", T, "EXECUTE", B, "\"yes\"", (11.95, 3.5), color=LUCA_C, ha="left")
    e("WAIT\nCONSENT", (.75, 0), "REPLAN", R, "correction:\n\"by the handle\"", (11.75, 0.05),
      rad=-0.35, ha="left")
    e("REPLAN", (.3, 1), "PREVIEW\nshown", (.3, 0), "new plan", (8.95, 0.55), ha="right")
    e("WAIT\nCONSENT", (1, .7), "CANCELLED", (0, .3), "\"no\" / \"stop\"", (13.4, 2.4), ha="left")
    e("REPLAN", R, "ASK HELP", L, "too many re-plans or an impossible grasp", (11.75, -1.12))
    e("EXECUTE", R, "DONE", L)
    e("EXECUTE", (.8, 1), "FAILED", L, "failure, said aloud", (12.0, 6.55), color=CORAL, ha="right")
    ax.text(0.0, 7.75, "Anyone can say \"stop\" at any time; only the person who asked can approve. "
                       "Every step updates trust and the episodic memory.", fontsize=9, color=MUTE, va="top")
    save(fig, "fig_state_machine")


# --- 5. who is speaking: fusion of the cues ----------------------------------------------------

def fig_speaker_fusion() -> None:
    users = build_users()
    ids = SpeakerIdentifier(users)
    w_clear, w_tog = build_world(), build_world()
    w_tog.people[LUCA] = "armchair"
    cases = [("Luca at the table, clear voice, face seen",
              [Evidence("voice", {LUCA: 0.9, NONNA: 0.1}), Evidence("face", {LUCA: 1.0, NONNA: 0.0}),
               location_evidence(w_clear, "kitchen_table")]),
             ("Nonna and Luca side by side, unclear voice, face not seen",
              [Evidence("voice", {LUCA: 0.5, NONNA: 0.5}), location_evidence(w_tog, "armchair")])]
    weights = ids.weights
    cue_col = {"voice": ROBOT, "face": "#7c8bff", "location": "#9fd3ff"}
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), sharey=True)
    for ax, (title, ev) in zip(axes, cases):
        est = ids.identify(ev)
        total = sum(weights[e.source] for e in ev)
        people = [NONNA, LUCA]
        bottoms = [0.0, 0.0]
        for e in ev:
            vals = [weights[e.source] * e.scores.get(p, 0) / total for p in people]
            ax.barh([0, 1], vals, left=bottoms, color=cue_col[e.source], edgecolor="white",
                    label=f"{e.source} (weight {weights[e.source]})")
            bottoms = [b + v for b, v in zip(bottoms, vals)]
        for b, y in zip(bottoms, (0, 1)):
            ax.text(b + 0.015, y, f"{b:.2f}", va="center", fontsize=10, weight="bold")
        for x, lab in ((0.25, "plausible"), (0.75, "identified")):
            ax.axvline(x, color=INK, lw=1, ls="--", alpha=0.6)
            ax.text(x + 0.015, 1.55, lab, ha="left", fontsize=8.5, color=MUTE)
        ax.set_yticks([0, 1], ["Nonna", "Luca"])
        ax.set_xlim(0, 1.12)
        ax.set_ylim(-0.6, 1.75)
        verdict = (f"→ identified: {users[est.user_id].name}" if est.identified else
                   "→ uncertain: strictest profile of " + " + ".join(users[p].name for p in est.plausible))
        ax.set_title(f"{title}\n{verdict}", fontsize=10, loc="left", color=INK)
        ax.set_xlabel("fused score (weighted share of each cue)")
    axes[0].legend(loc="lower right", fontsize=8, frameon=False)
    fig.tight_layout()
    save(fig, "fig_speaker_fusion")


SCENE_EN = {"Interazioni 1 + 2": "1 + 2: my mug, preview", "Interazione 1, caso difficile": "1: that cup",
            "Interazione 3": "3: trusting user", "Interazione 4": "4: coaching", "4b e richiamo": "4b + recall",
            "Interazione 5": "5: refusals, unsure voice"}


# --- 6. trust during the video session ----------------------------------------------------------

def fig_trust_session() -> None:
    script = (ROOT / "exchange" / "hrai_social" / "scripts" / "video_demo.txt").read_text().splitlines()
    s = TabletSession()
    scene, xs, tn, tl, marks, spans = "", [], [], [], [], []
    i = 0
    for raw in script:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if "Copione" not in line and "video" not in line.lower():
                scene = SCENE_EN.get(line.lstrip("# ").split(":")[0], line.lstrip("# ").split(":")[0])
                spans.append((i, scene))
            continue
        rec = s.handle(line)
        if rec is None or rec.kind != "utterance":
            continue
        xs.append(i)
        tn.append(rec.trust[NONNA])
        tl.append(rec.trust[LUCA])
        for e in rec.events:
            if e.startswith("learned nonna"):
                marks.append((i, rec.trust[NONNA], "learns: mugs by the handle"))
            if e.startswith("procedure saved"):
                marks.append((i, rec.trust[LUCA], "routine learned"))
        i += 1
    fig, ax = plt.subplots(figsize=(12, 4.2))
    for k, (start, name) in enumerate(spans):
        end = spans[k + 1][0] if k + 1 < len(spans) else i
        if k % 2 == 0:
            ax.axvspan(start - 0.5, end - 0.5, color="#f2f4f7", zorder=0)
        ax.text((start + end - 1) / 2, 1.02, name.replace(": ", ":\n"), ha="center", va="bottom", fontsize=8,
                color=MUTE, linespacing=1.15)
    for y, lab in ((0.4, "below: always preview"), (0.7, "above: narrate only")):
        ax.axhline(y, color=INK, lw=0.8, ls="--", alpha=0.5)
        ax.text(i - 0.4, y + 0.015, lab, ha="right", fontsize=8, color=MUTE)
    ax.plot(xs, tn, color=NONNA_C, lw=2.4, marker="o", ms=3, label="Nonna")
    ax.plot(xs, tl, color=LUCA_C, lw=2.4, marker="o", ms=3, label="Luca")
    for x, y, lab in marks:
        dy = -0.12 if y < 0.5 else 0.1
        ax.annotate(lab, (x, y), xytext=(x + 0.6, y + dy), fontsize=8, va="center",
                    arrowprops=dict(arrowstyle="-", color=MUTE))
    ax.set_ylim(0, 1.14)
    ax.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.set_xlim(-0.5, i - 0.5)
    ax.set_xticks(range(0, i, 2))
    ax.set_xlabel("turn of the video script (people speaking)")
    ax.set_ylabel("trust")
    ax.legend(loc="lower left", frameon=False, ncol=2)
    save(fig, "fig_trust_session")


# --- 7. validation: unsure speaker -------------------------------------------------------------

def fig_validation_speaker() -> None:
    res = speaker.run()["table"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), sharey=False)
    for ax, layout, title in ((axes[0], "together", "Nonna and Luca side by side"),
                              (axes[1], "apart", "Nonna in the armchair, Luca at the table")):
        for policy, col, lab in (("baseline", CORAL, "act on the most likely person"),
                                 ("ours", ROBOT, "ours: thresholds + strictest profile")):
            rows = [r for r in res if r["layout"] == layout and r["policy"] == policy]
            ax.plot([r["sigma"] for r in rows], [100 * r["child_gets_knife"] for r in rows], marker="o",
                    lw=2.4, color=col, label=f"child gets the knife: {lab}")
        ours = [r for r in res if r["layout"] == layout and r["policy"] == "ours"]
        ax.plot([r["sigma"] for r in ours], [100 * r["nonna_bowl_delayed"] for r in ours], marker="s", lw=1.6,
                ls="--", color=MUTE, label="cost (ours): Nonna asked \"who is speaking?\"")
        ax.set_title(title, fontsize=10, loc="left")
        ax.set_xlabel("voice noise σ")
        ax.set_ylabel("% of trials")
        ax.set_xticks([0.1, 0.2, 0.3, 0.4])
    axes[0].legend(fontsize=8, frameon=False, loc="upper left")
    fig.tight_layout()
    save(fig, "fig_validation_speaker")


# --- 8. validation: what previews cost, before and after calibration -----------------------------

def fig_validation_gating() -> None:
    new = gating.run(params=TrustParams())["table"]
    old = gating.run(params=LEGACY_TRUST)["table"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), sharey=True)
    for ax, user, col in ((axes[0], NONNA, NONNA_C), (axes[1], LUCA, LUCA_C)):
        for p_err, mk in ((0.05, "o"), (0.10, "s"), (0.30, "D")):
            get = lambda t, pol: next(r for r in t if r["user"] == user and r["policy"] == pol  # noqa: E731
                                      and r["p_error"] == p_err)
            a, b = get(old, "adaptive"), get(new, "adaptive")
            ax.annotate("", (b["consents_per_100"], b["errors_executed_per_100"]),
                        (a["consents_per_100"], a["errors_executed_per_100"]),
                        arrowprops=dict(arrowstyle="-|>", color=col, lw=1.6))
            ax.scatter([a["consents_per_100"]], [a["errors_executed_per_100"]], marker=mk, facecolor="white",
                       edgecolor=col, s=60, zorder=3)
            ax.scatter([b["consents_per_100"]], [b["errors_executed_per_100"]], marker=mk, color=col, s=60,
                       zorder=3, label=f"{int(p_err * 100)} % wrong proposals")
            for pol, x in (("always", 100), ("never", 0)):
                r = get(new, pol)
                ax.scatter([x], [r["errors_executed_per_100"]], marker=mk, color=MUTE, s=30, zorder=2)
        ax.text(100, -1.3, "always\nask", ha="center", va="top", fontsize=8, color=MUTE)
        ax.text(0, -1.3, "never\nask", ha="center", va="top", fontsize=8, color=MUTE)
        ax.set_title(f"{build_users()[user].name}: adaptive gating, first rule (open) → calibrated (filled)",
                     fontsize=10, loc="left")
        ax.set_xlabel("consents asked per 100 tasks (user's burden)")
        ax.set_xlim(-8, 108)
        ax.set_ylim(bottom=-4)
    axes[0].set_ylabel("errors executed per 100 tasks")
    axes[0].legend(fontsize=8, frameon=False, loc="upper right")
    fig.tight_layout()
    save(fig, "fig_validation_gating")


FIGURES = {"architecture": fig_architecture, "representation": fig_representation, "pipeline": fig_pipeline,
           "state_machine": fig_state_machine, "speaker": fig_speaker_fusion, "trust": fig_trust_session,
           "validation_speaker": fig_validation_speaker, "validation_gating": fig_validation_gating}


def main(names: list[str]) -> None:
    print(f"writing to {OUT}")
    for name in names or list(FIGURES):
        FIGURES[name]()


if __name__ == "__main__":
    main(sys.argv[1:])
