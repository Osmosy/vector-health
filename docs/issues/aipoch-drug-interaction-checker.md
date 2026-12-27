# Issue for aipoch/medical-research-skills

**Sent:** 2026-12-27 — https://github.com/aipoch/medical-research-skills/issues/36

**Title:** `drug-interaction-checker`: unknown drug returns «No known interactions found»; dangerous combinations are missed

**Body:**

The `drug-interaction-checker` skill in this repository can return a false all-clear for medication checks. Reproduced with `python3 scripts/main.py --drugs A B` from the skill directory:

| Input | Current answer | Expected |
|---|---|---|
| `nitroglycerin sildenafil` | no interactions | contraindicated (FDA label, section 4.1) |
| `simvastatin clarithromycin` | Moderate | contraindicated (DailyMed label, section 4) |
| `Аторвастатин Кларитромицин` | no interactions | «drug not recognized» |
| `clopidogrell omeprazole` (typo) | no interactions | «drug not recognized» |

Root causes in `scripts/main.py`:

- unknown drug names are never reported; `warnings` stays empty;
- `check_cyp450_interactions` (line 349) assigns `MODERATE` to any CYP interaction;
- the code contains only 22 drug pairs and 10 class pairs; `references/interactions_db.json` and `cyp450_substrates.json` are not read, although `SKILL.md` says they are used.

For a medication-safety skill this is a dangerous failure mode: «no known interactions» is shown both when there are none and when the checker does not know one of the drugs. Could you either fix the unknown-drug handling and severity classification, or remove the skill from the collection? We have removed it from our vendored copy in the meantime and would be glad to re-add a corrected version.
