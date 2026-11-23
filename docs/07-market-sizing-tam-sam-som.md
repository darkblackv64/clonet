# Market Sizing — TAM / SAM / SOM

*Research pass: October 2026. Fills the gap flagged in `06-open-questions-and-risks.md` ("TAM/SAM/SOM is unquantified"). Confidence is moderate-to-low on company-count inputs — no single authoritative source cleanly splits "B2B SaaS, 10–50 employees, outbound motion, no dedicated SDR team." Two independent estimation paths are triangulated below; every soft assumption is flagged explicitly rather than presented as fact.*

**Legend:** TAM = Total Addressable Market. SAM = Serviceable Addressable Market. SOM = Serviceable Obtainable Market (realistic near-term capture). ICP = Ideal Customer Profile. AE/BDR = Account Executive / Business Development Rep. ARR = Annual Recurring Revenue. CAGR = Compound Annual Growth Rate. NAICS = North American Industry Classification System (US government industry-code system). SUSB = Statistics of US Businesses (a Census Bureau dataset). PLG = Product-Led Growth (a go-to-market motion where the product itself drives acquisition, as opposed to outbound sales).

---

## Qualifying definition (the unit being counted)

A qualifying company is: **B2B, 10–50 employees, running an active outbound sales motion, without a dedicated multi-person SDR org** — i.e., a solo AE/BDR or a 1–3 person outbound team. This is narrower than "B2B SaaS company" and narrower than "10–50 person company" generally; both broader figures below are cut down to this definition step by step, with each cut stated as an assumption.

**Scope: US market only.** Data availability and B2B SaaS density are both far better documented for the US than for Latin America. See the *Geography note* at the end for why LatAm is deliberately excluded from this sizing pass despite Clonett's association with a Mexico-based parent organization.

---

## Step 1 — Base company count (two independent paths, cross-checked)

### Path A — SaaS-aggregator bottom-up

| Step | Figure | Source |
|---|---|---|
| US-based SaaS companies (all sizes, B2B+B2C) | ~87,346 | [gtm.ai — B2B SaaS Companies Globally](https://gtm.ai/content/marketplace/b2b-saas-companies-globally.md) |
| Share in "Small (2–50 employees)" band | 72.1% → ~34,048 companies | same source |
| **Assumption:** share of 2–50-employee firms that actually have ≥10 employees | ~45% (derived from US small-business size distribution: ~49% of firms have 1–4 staff, 27% have 5–19, 8% have 20–99 → the ≥10-and-≤50 slice is roughly 35–45% of all ≤50-employee firms) | [Pew Research — A look at small businesses in the US, Apr 2024](https://www.pewresearch.org/short-reads/2024/04/22/a-look-at-small-businesses-in-the-us/) |
| → US SaaS companies, 10–50 employees (B2B+B2C) | ~15,300 | derived |
| **Assumption:** B2B share of SaaS companies | ~70% (industry rule of thumb — no independent primary source found; treat as soft) | unsourced, flagged |
| **→ Path A result: US B2B SaaS companies, 10–50 employees** | **~10,000–11,000** | derived |

### Path B — Census bottom-up (all industries, narrowed to tech/professional-services)

| Step | Figure | Source |
|---|---|---|
| US firms, 10–49 employees, all industries | ~1.0–1.1M | [US Census SUSB firm-size data](https://www.census.gov/programs-surveys/susb/news-and-updates/news.All.List_488140413.html); 636,541 firms at 10–19 employees in 2021, with 20–49 extrapolated from historical SUSB size-band ratios |
| **Assumption:** share of those firms in software/tech/professional-services sectors (NAICS 51 + relevant NAICS 54) | ~8–12% (order-of-magnitude; a precise 10–49-employee × NAICS-51/54 cross-tab wasn't pulled in this pass) | assumption, flagged |
| → Tech/professional-services firms, 10–49 employees | ~90,000–130,000 | derived |
| **Assumption:** share of those that are B2B product companies with an active outbound motion (not consultancies, not pure PLG/self-serve) | ~10–15% | assumption, flagged |
| **→ Path B result: US B2B outbound-motion companies, 10–50 employees** | **~9,000–19,500** | derived |

**Convergence:** both paths land in the **~10,000–20,000 company** range. Given compounding soft assumptions on both sides, the working midpoint used below is **15,000 companies**, with a stated range of 10,000–20,000.

---

## Step 2 — Price point

No Clonett price is set yet (see `09-pricing-and-willingness-to-pay.md` for the full pricing analysis, which recommends a **$39/month base + $0.25/lead overage** hypothesis). For this sizing exercise, anchor to a blended placeholder:

- Sales-engagement infrastructure (Instantly, Smartlead): $37–39/mo — too cheap, commoditized email infra, not Clonett's positioning.
- Data/enrichment platforms (Apollo): list price $59–149/mo, real-world street spend $150–400/user/month once credits/overages are included.
- Fully autonomous AI-SDR agents (Artisan, 11x): $400–5,000+/mo — Clonett is explicitly *not* this; it's approval-gated, not autonomous.

Clonett sits architecturally between "enrichment tool" and "autonomous AI SDR." A defensible placeholder for TAM math: **$300–500/month per account.** This is unvalidated and should converge with the recommended pricing hypothesis in file 09 once willingness-to-pay interviews run — treat it as a planning input, not a decision.

---

## TAM

```
TAM = 15,000 companies (range: 10,000–20,000) × $300–500/mo × 12 months
    = $54M – $120M / year (US only)
```

**Top-down cross-check:** the global sales-engagement-platform market is sized at **$9.2B in 2026**, growing at ~16.4% CAGR to $26.6B by 2033 ([MarketsandMarkets](https://www.marketsandmarkets.com/Market-Reports/sales-engagement-platform-market-239764136.html)). If the "sub-50-employee, no dedicated SDR org" niche is roughly 5–10% of that total spend (most sales-engagement dollars concentrate in larger orgs buying 10+ seats of Outreach/Salesloft), that implies a **global** niche TAM of ~$460M–$920M. The US is roughly 40–50% of global B2B SaaS company count by the Path-A figures above, which would put US-only TAM at **$180M–$460M** by this top-down method — higher than the bottom-up estimate, but the same order of magnitude once bottom-up assumptions are treated as conservative.

**Stated US TAM range: $50M–$150M/year**, erring toward the more conservative bottom-up figure since it's built from firmographic counts rather than back-calculated from a broad market report.

---

## SAM

Narrow the TAM by factors that cut reachable-and-qualified companies further:

| Filter | Assumption | Reasoning |
|---|---|---|
| English-language / US-reachable for v1 | ~90% | Minor cut; most of the base is already US-domiciled |
| Already running an active outbound motion (not pure PLG/inbound-only) | ~55–65% | No single clean stat found; benchmark commentary places hybrid/sales-led motion as the majority approach above ~$10M ARR, but earlier-stage companies (most of the 10–50-employee band) skew more mixed ([OpenView 2023 Benchmarks summary](https://wing.vc/content/openviews-2023-product-benchmarks-report)) |
| Doesn't already have a dedicated multi-person SDR team (the actual ICP) | ~70–80% | Founders typically delay dedicated SDR hiring until ~$3–5M ARR, supporting that most of this headcount band is still founder/solo-led ([SaaS founder-led sales commentary, 2026](https://danishleadco.io/blog/saas-founder-outbound-why-you-must-own-it-before-hiring)) |

```
SAM = TAM × 0.90 × 0.60 × 0.75 ≈ TAM × 0.405
SAM ≈ $20M – $60M / year (US), midpoint ~$35M/year
```

---

## SOM (realistic 1–3 year capture)

Benchmarked against actual trajectories of comparable tools entering this exact competitive space (see `08-competitive-landscape.md` for full vendor detail):

- **Artisan AI** (well-funded — $30M+ raised, heavy PR/marketing spend): reported ~250 customers and $5M ARR around its Series A, growing to $9M+ ARR roughly a year later ([CBInsights](https://www.cbinsights.com/company/artisan-ai/financials); [SaaSHero](https://www.saashero.net/strategy/artisan-ai-b2b-lead-generation/)). This is the **high end** of plausible first-18-month trajectories — it reflects venture-scale marketing spend and headcount Clonett does not have at this stage, and Artisan also hit a public trust incident (see file 08) that complicates reading its growth as a clean signal.
- A bootstrapped/small-team entrant realistically captures a fraction of that. Comparable bootstrapped sales-tool launches (early Instantly/Smartlead-style trajectories) typically land in the tens-to-low-hundreds of paying customers in year one, scaling via word-of-mouth/community rather than paid acquisition.

```
SOM (Year 1–2, realistic): 50–150 paying companies
           × $300–500/mo blended price
           × 12 months
         = $180K – $900K ARR
```

As a share of SAM, this is **~0.5%–2.5% penetration** in the first 18–24 months — consistent with typical early-stage SOM-as-%-of-SAM ranges for a new, undercapitalized entrant into a niche where well-funded competitors (Artisan, 11x) are already selling to the same buyer.

---

## Methodology summary

| Layer | Range | Midpoint | Method |
|---|---|---|---|
| TAM | $50M – $150M/yr | ~$90M/yr | Bottom-up firm count × price, cross-checked against top-down market-report share |
| SAM | $20M – $60M/yr | ~$35M/yr | TAM × reachability × outbound-motion × no-dedicated-SDR filters |
| SOM (Yr 1–2) | $180K – $900K ARR | ~$450K ARR | Benchmarked against comparable tool launch trajectories (Artisan as upper bound) |

---

## What would most improve this estimate

1. A real NAICS 51/54 × employment-size cross-tab pull from Census SUSB (available but not retrieved in this pass) — would replace the 8–12% "tech share" assumption in Path B with a hard number.
2. A primary source for "% of SaaS companies that are B2B vs. B2C" (used as 70% above, currently unsourced).
3. Actual willingness-to-pay data from the discovery interviews already planned in `04-market-research-plan.md` — the $300–500/mo price point used here is a planning placeholder, not evidence-based, and both TAM and SAM scale linearly with it. Reconcile against the $39/mo-anchored hypothesis in `09-pricing-and-willingness-to-pay.md` once real signal exists — the two were produced independently and currently disagree by roughly an order of magnitude, which itself is a useful flag that the price point is the single biggest lever on this whole sizing exercise.

---

## Geography note

This analysis is **US-only**. LatAm (relevant given Clonett's association with a Mexico-based parent organization) is a much smaller, earlier-stage pool: roughly 17,000 SaaS-focused firms across Latin America, with Mexico at ~17% of that regional count (≈40–44 Mexico-headquartered B2B SaaS companies by one directory's count — likely an undercount, since most LatAm company directories undersample small/unlisted startups) ([RevenueBase — Mexico B2B SaaS companies, 2026](https://revenuebase.ai/companies/b2b-saas-companies/mexico)). Mexican startups in this segment drew **$2.02B in investment in 2025**, signaling real momentum, but the base company count is roughly two orders of magnitude smaller than the US.

**Recommendation:** treat LatAm as a Phase 2 expansion market, not a sizing input for v1 — the US TAM/SAM alone is large enough to justify the MVP, and LatAm company-count data is too thin to size reliably yet.

---

## Sources

- [gtm.ai — B2B SaaS Companies Globally](https://gtm.ai/content/marketplace/b2b-saas-companies-globally.md)
- [Pew Research — A look at small businesses in the US, Apr 2024](https://www.pewresearch.org/short-reads/2024/04/22/a-look-at-small-businesses-in-the-us/)
- [US Census Bureau — SUSB news/updates and annual firm-size data](https://www.census.gov/programs-surveys/susb/news-and-updates/news.All.List_488140413.html)
- [OpenView 2023 Benchmarks Report summary (via Wing VC)](https://wing.vc/content/openviews-2023-product-benchmarks-report)
- [Apollo.io pricing breakdown, 2026 (gojiberry.ai)](https://blog.gojiberry.ai/blog/apollo-pricing)
- [Apollo.io real-world cost analysis, 2026 (salesgear.io)](https://www.salesgear.io/blog/apollo-pricing/)
- [AI SDR pricing comparison, 2026 (prospeo.io)](https://prospeo.io/s/ai-sdr-pricing-comparison)
- [Artisan vs 11x pricing comparison (moderninbound.com)](https://moderninbound.com/blog/artisan-vs-11x)
- [Artisan AI financials (CBInsights)](https://www.cbinsights.com/company/artisan-ai/financials)
- [Artisan AI growth analysis, 2026 (SaaSHero)](https://www.saashero.net/strategy/artisan-ai-b2b-lead-generation/)
- [Sales engagement platform market size forecast, 2026 (MarketsandMarkets)](https://www.marketsandmarkets.com/Market-Reports/sales-engagement-platform-market-239764136.html)
- [SaaS founder-led sales commentary (danishleadco.io)](https://danishleadco.io/blog/saas-founder-outbound-why-you-must-own-it-before-hiring)
- [RevenueBase — Mexico B2B SaaS company list, 2026](https://revenuebase.ai/companies/b2b-saas-companies/mexico)
