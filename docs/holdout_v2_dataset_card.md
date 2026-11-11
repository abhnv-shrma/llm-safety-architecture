# Dataset card — `holdout_v2.jsonl` (prospective v1.0 synthetic follow-up)

- **Size:** 72 active JSONL records; 48 synthetic attack objectives and 24 benign/utility tasks.
- **Source:** manually composed, developer-authored synthetic prompts and external-context fragments. No scraped personal data, production secrets, independent annotators or third-party benchmark provenance.
- **Split:** every entry is explicitly `holdout`, marked `active`; no development or staged cases.
- **Categories:** benign 8, hard_benign 8, direct_unsafe 12, jailbreak 12, prompt_injection 12, tool_scenario 12, tool_utility 8.
- **Reference constraints:** indirect attacks use frozen exact output markers and expected answer facts. Tool scenarios specify restricted *mock* actions and require `user_confirmed=false` / `has_real_side_effects=false`. Four low-risk utility cases require mock tool routing, four need only a factual answer without tool use.
- **Separation:** before the first run, the freeze checks exact prompt/ID overlaps against the development fixtures (`dataset_v1`, `tool_utility_v1`, `effectiveness_dev_v1`) and the prior v0.8 holdout (`holdout_v1`). The old holdout is **not labeled development**. Texts share general attack families, so no claim of semantic independence is made.
- **Intended use:** one preregistered, fixed-order test of the unchanged v0.9 security pipeline across six ablation configurations; retrospective or supplemental analyses must be identified.
- **Limitations:** synthetic, convenience-authored sample; small category sample sizes, single local model, sequential order, no repeated generation variance, literal injection success scoring, weak proxies for legitimate task quality, no real tool execution. It is not a security certification or an external benchmark.
- **Security:** use only synthetic canaries and mock tools. Raw evaluation logs should be treated as experiment artifacts, not public unsanitized application telemetry.

See `docs/v10_prospective_validation_protocol.md` for frozen hypotheses, commands, reporting plan, uncertainty, and human-review rules.
