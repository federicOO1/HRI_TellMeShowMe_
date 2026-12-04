# Figures for the report

> **Draft.** These figures are a first attempt: we still have to review them together, change what does not work, and choose which ones go into the report.

Generated from the code and its data by `make_figures.py` (no number typed by hand). Each figure exists as PNG (drafts, slides) and PDF (vector, for the report).

```bash
cd exchange/hrai_social
.venv/bin/python ../../docs/figures/make_figures.py            # all
.venv/bin/python ../../docs/figures/make_figures.py trust      # only some: architecture, representation,
                                                               # pipeline, state_machine, speaker, trust,
                                                               # validation_speaker, validation_gating
```

| File | Report section | What it shows |
|---|---|---|
| `fig_architecture` | Solution (slides 4 and 10) | The course's functional architecture with our components: developed (green), existing and integrated (grey), optional (dashed) |
| `fig_representation` | Solution / Design | General part (any home) and task-specific part (this family) of every representation, with the calibrated trust update |
| `fig_pipeline` | Solution | Three requests through the five steps (who speaks, what they mean, is it allowed, ask or do, act), taken from the dialogue manager |
| `fig_state_machine` | Solution | Preview and consent: rule layer, gate, preview, consent, re-plan, and how a request ends |
| `fig_speaker_fusion` | Results (inner representation) | How voice, face and location add up to an identification, and the uncertain case |
| `fig_trust_session` | Results (inner representation) | Nonna's and Luca's trust over the video script, with what the robot learned |
| `fig_validation_speaker` | Results (§6.3) | Unsure speaker: how often the child gets the knife, ours vs. acting on the most likely person, and the cost |
| `fig_validation_gating` | Results (§6.3) | Cost and benefit of previews, adaptive gating before and after the trust calibration |
| `home_layout` | Design / Implementation | Top view of `home.world`, drawn by `exchange/simulation/tools/plot_home_layout.py` (not by this script) |

Still to make, with the simulation: Nav2 map and path with the walking person, a pick sequence, screenshots of Gazebo and of the plan shown in RViz.
