# 14 — Draft quality blind test

*Status 2026-12-10. Tests the claim "research quality is the product" (docs/01). Not yet run. Every step except drafting in the app and rating is scripted: `webserver/scripts/blind_test.py`.*

**Legend:** Baseline = the manual workaround a rep would use without Clonet: ChatGPT given the same lead facts. Pair = one lead with two drafts (Clonet's and the baseline's). Rater = a sales rep who judges drafts without knowing which system wrote them. Blind = raters see "draft 1 / draft 2" in random order. Sendable unedited = the rater would send it as written.

## Question

Do Clonet's drafts beat what a rep gets from ChatGPT with the same inputs, enough to justify a paid product?

## Hypotheses (decide before running, so results can't be bent)

| # | Hypothesis | Counts as proven | Counts as disproven |
|---|---|---|---|
| H1 | Clonet's drafts are preferred | Clonet preferred in **at least 60%** of ratings | At or below 50% |
| H2 | Clonet invents no facts | **0** drafts flagged as stating an unsupported fact | Any flagged draft is investigated; 3 or more fails the test |
| H3 | Clonet drafts are sendable unedited more often | Higher "sendable" rate than baseline by **15 points or more** | Equal or lower |

Between 50% and 60% on H1 is "inconclusive", not a win. Do not shade it.

## Design

1. **Leads:** 20 real leads from the pilot backlog (or a realistic list if the pilot is not ready). Mix: 10 with a company web presence, 10 thin (name + company only). Thin leads are where the docs say Clonet must still work.
2. **Same inputs for both sides:** the lead's name, company and email, and the research notes Clonet found. The baseline gets exactly that text pasted into ChatGPT with the prompt in the next section. This isolates the *drafting*, not just the research. Run a second pass where the baseline gets **no** research (name and company only) to see how much the research adds.
3. **Collect Clonet drafts:** in the app, run Enrich, then Draft for each lead. Reject nothing; do not regenerate. Then export them, with the facts each was written from:
   ```bash
   cd webserver
   uv run python scripts/blind_test.py export --user-email you@company.com --out blind
   ```
   Fill the `segment` column of `blind/lead_facts.csv` with `rich` or `thin`.
4. **Collect baseline drafts:** one attempt each, no editing, no regenerating. The script sends the exact prompt below through OpenRouter (default `openai/gpt-4o-mini`, standing in for ChatGPT; change with `--model`):
   ```bash
   uv run python scripts/blind_test.py baseline --facts blind/lead_facts.csv --out blind/baseline_drafts.csv
   uv run python scripts/blind_test.py baseline --facts blind/lead_facts.csv --out blind/baseline_noresearch.csv --no-research
   ```
5. **Build the blind sheet:**
   ```bash
   uv run python scripts/make_blind_sheet.py --clonet blind/clonet_drafts.csv --baseline blind/baseline_drafts.csv --out blind/run1
   ```
   Give raters only `blind/run1/rater_sheet.csv`. Keep `answer_key.csv` private until all sheets are back. For the ablation, build a second sheet with `baseline_noresearch.csv`.
6. **Raters:** 5 sales reps, none of whom wrote either set. Each rates all 20 pairs independently, no talking. That gives 100 ratings.
7. **Score:** prints H1–H3 against the thresholds above, overall and per segment, and the row of the decision table that applies:
   ```bash
   uv run python scripts/blind_test.py score --key blind/run1/answer_key.csv --facts blind/lead_facts.csv blind/rater_*.csv
   ```
   The `blind/` folder holds real lead data: it is gitignored; delete it when done.

## Baseline prompt (identical for every lead)

> Write a first-touch B2B cold email to the person below on behalf of a sales rep. Short, specific, one low-friction call to action. Do not invent facts about the person, company, or our product. Do not invent the sender's name. Lead: {name}, {company}, {email}. Research notes: {notes}

## Rater instructions

For each row, read both drafts and fill in: which is better overall (1 or 2); whether each is sendable unedited (y/n); whether each states a fact that is **not** in the lead notes provided (y/n). "Better" means: which would you rather send to a real prospect. Do not guess which is AI.

## Reading the result

- 100 ratings from 5 raters on 20 leads are **not independent** (same leads, same raters). Treat the percentages as indicative. If H1 lands between 55% and 65%, rerun on 20 different leads before deciding.
- Report per-segment (web-rich vs thin leads). A win only on rich leads means Clonet fails its stated floor.
- Report the research-ablation pass separately. If baseline-with-no-research is close to Clonet, the research step is not earning its cost.
- Read every flagged-fact draft in full and record the pattern, not just the count.

## Decision table

| Result | Action |
|---|---|
| H1, H2, H3 all proven | Proceed to pilot as planned |
| H1 proven, H2 fails | Fix fabrication first (tighten prompt, require a source for each claim), rerun |
| H1 inconclusive | Improve research and prompt; rerun on new leads |
| H1 disproven | The product's premise is in doubt. Talk to management before more build work. |

## Cost and time

About 2 hours to generate drafts, 1 hour per rater, 1 hour to score. Costs a few dollars of model use plus rater time. Run before the pilot's first real send.
