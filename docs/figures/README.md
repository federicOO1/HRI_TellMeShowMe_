# Figures for the report

> **Draft.** These figures are a first attempt: we still have to review them together, change what does not work, and choose which ones go into the report.
>
> **Outdated since the merge of 4 December.** They were drawn from `main` before `sim-world-remote` was merged into it, so some show the code of 3 December. Still current: `fig_pipeline`, `fig_speaker_fusion`, `fig_validation_speaker`, `fig_validation_gating` and `home_layout` (drawn again on the merged code, they come out the same). To update in `make_figures.py`:
> - `fig_architecture`: keep Whisper (the microphone was merged on 18 December), remove "intents EN/IT" (the project is English only); add the negotiation, the LLM fallback parser as developed (with Ollama · qwen3:8b as the existing part), and the ROS side we built (social node, `RosRobot`, ROS tablet, RViz preview, `home.world` and map, walking person, object attacher).
> - `fig_representation`: "il solito tè" becomes "the usual tea"; add a row for the alternatives of the negotiation (substitutes, similar people, Nonna's almonds in the history).
> - `fig_state_machine`: a refusal by a person's restriction leads to the negotiation, a child-safety refusal to "Shall I ask Nonna?"; the gate labels should match `gating.py` (narrate when trust is high, or medium with nothing risky); a request read by the LLM always gets a preview.
> - `fig_trust_session`: `SCENE_EN` still has the Italian headers of the old video script; on today's English script (with 5b) comment lines become scene names and the labels overlap. Use the English headers, and count a comment as a scene only when its head is one of them.
> - New: figures for validation experiments 5 (negotiation) and 6 (parsing).

Generated from the code and its data by `make_figures.py` (no number typed by hand). Each figure exists as PNG (drafts, slides) and PDF (vector, for the report). The script needs matplotlib, which is in `exchange/hrai_social/requirements-dev.txt`: in a venv made before 4 December, run `.venv/bin/pip install -r requirements-dev.txt` again.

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
