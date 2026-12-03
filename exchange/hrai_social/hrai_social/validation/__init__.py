"""Functional validation of the social layer (report §6.3).

Four experiments, each a module with run() -> dict:
- references: which object a request means (hand-labelled, through the dialogue manager);
- norms: unsafe requests refused, and only those (all combinations + critical cases);
- speaker: what happens when the robot is unsure who is speaking (Monte Carlo);
- gating: what previews cost and buy (simulated users, §7.4 protocol).

Run them all with `python -m hrai_social.validation`.
"""
