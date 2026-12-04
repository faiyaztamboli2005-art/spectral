# Explain layer: scope and limits

**Question answered:** given a recorded incident, which input channel and which hidden units are responsible for the abnormal behaviour?

**Method (offline, never in the 1 kHz path)**
1. Spectral surge: how much did each input channel's DFT-bin power rise in the post-trip region relative to the pre-fault region?
2. Causal ablation of inputs: replay the recorded inputs through the same policy with one channel replaced by its pre-fault mean; measure how much of the abnormal action energy disappears.
3. Causal ablation of hidden units: clamp units to their pre-fault mean; rank by reduction; ablate the top-3 together and compare with 300 random triples (empirical p-value).
4. Write `explanation.json` and `incident_report.md`; the incident file carries a SHA-256 of the raw arrays.

**What it does not do:** it does not prove a mechanism, does not handle real VLA-scale models, and has one tested fault type.
**Next steps toward a real model:** hooks on an open model's hidden states, per-head attention-graph spectra, interventions via activation patching, and a labelled incident set.
