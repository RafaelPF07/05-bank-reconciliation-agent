# Learning

Links were checked on 2026-10-22. Where a page blocked automated fetching, it says so.

## Domain: UK construction tax

- HMRC, What you must do as a CIS contractor: https://www.gov.uk/what-you-must-do-as-a-cis-contractor (rates 20% / 30% / 0%, what the deduction applies to, payment on the 22nd, statements within 14 days of tax month end)
- HMRC, CIS 340, Construction Industry Scheme guide for contractors and subcontractors: https://www.gov.uk/government/publications/construction-industry-scheme-cis-340 (updated 27 August 2026; read the section on making deductions, and look for the rounding rule)
- HMRC, VAT domestic reverse charge technical guide: https://www.gov.uk/guidance/vat-reverse-charge-technical-guide (start date 1 March 2021, end user and intermediary supplier, 5% disregard, invoice wording)
- HMRC, How to use the VAT reverse charge if you supply building and construction services: https://www.gov.uk/guidance/how-to-use-the-vat-reverse-charge-if-you-supply-building-and-construction-services
- HMRC, VAT Notice 708, Buildings and construction: https://www.gov.uk/guidance/buildings-and-construction-vat-notice-708 (zero rating for new dwellings)

## Domain: accounting

- OpenStax, Principles of Financial Accounting (free): https://openstax.org/details/books/principles-financial-accounting (double entry, bank reconciliations, accounts payable and receivable)
- Wikipedia, Bank reconciliation: https://en.wikipedia.org/wiki/Bank_reconciliation (short orientation only)

## Matching, algorithms and calibration

- Subset sum problem: https://en.wikipedia.org/wiki/Subset_sum_problem (NP-completeness, pseudo-polynomial DP, meet-in-the-middle)
- SciPy `linear_sum_assignment` (Hungarian method): https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.linear_sum_assignment.html
- Record linkage overview: https://en.wikipedia.org/wiki/Record_linkage (blocking, comparison vectors, thresholds)
- Fellegi and Sunter, A Theory for Record Linkage (1969): paper index page https://pubs.dbs.uni-leipzig.de/dc/node/742 (the original two-threshold match / possible match / non-match decision rule; your auto / review / no-match policy is the same shape)
- Christen, Data Matching: Concepts and Techniques for Record Linkage, Entity Resolution, and Duplicate Detection (Springer, 2012): https://link.springer.com/book/9783642311635 (blocking and evaluation chapters; the Springer site blocks scripted fetches, open it in a browser)
- Guo et al., On Calibration of Modern Neural Networks (2017): https://arxiv.org/abs/1706.04599 (reliability diagrams, expected calibration error)
- scikit-learn, Probability calibration: https://scikit-learn.org/stable/modules/calibration.html (isotonic and sigmoid calibration, reliability curves)
- Isotonic regression: https://en.wikipedia.org/wiki/Isotonic_regression

## Libraries and APIs

- RapidFuzz: https://rapidfuzz.github.io/RapidFuzz/ (`fuzz.ratio`, `partial_ratio`, `token_set_ratio`, the `processor` argument)
- ofxtools: https://ofxtools.readthedocs.io/en/latest/ (OFXTree parsing; the parser page has the `parse` / `convert` example)
- Xero, OAuth 2 authorization code flow: https://developer.xero.com/documentation/guides/oauth2/auth-flow
- Xero, Development accounts and the Demo Company: https://developer.xero.com/documentation/development-accounts
- Xero, API limits: https://developer.xero.com/faq/limits
- Xero, Pricing: https://developer.xero.com/pricing and policy updates https://developer.xero.com/faq/pricing-and-policy-updates
- Xero dev blog, Upcoming changes to Accounting API scopes: https://devblog.xero.com/upcoming-changes-to-xero-accounting-api-scopes-705c5a9621a0
- Anthropic, Structured outputs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs
- Anthropic, Models overview: https://platform.claude.com/docs/en/models/overview

## Motivation sources

- Bain, Technology Report 2026, The $100 billion SaaS opportunity hiding in cross-system labor: https://www.bain.com/insights/100-billion-saas-opportunity-hiding-in-cross-system-labor100-billion-saas-opportunity-hiding-in-cross-system-labor-technology-report-2026/
- PwC, 2026 Global AI Jobs Barometer press release: https://pwc.com/gx/en/news-room/press-releases/2026/pwc-2026-ai-jobs-barometer.html

## Concepts to be able to explain

Tick each one only when you can explain it to someone without notes.

- [ ] What a bank reconciliation proves, and what an unreconciled item is
- [ ] Debit and credit for a bank account and for a creditor; the entries for paying a bill
- [ ] 20% VAT on net; zero-rated vs exempt; why new-dwelling sales are zero-rated
- [ ] Domestic reverse charge: who accounts for the VAT, what the invoice says, what end user means
- [ ] CIS: the three rates, the deduction base (not VAT, not materials), when HMRC is paid, why the bank amount differs from the invoice
- [ ] Retention: held back from first payment, released later, often for several bills at once
- [ ] The $10,000 worked example, ending in the bank line and the HMRC payment
- [ ] FX difference between invoice-date and payment-date rates
- [ ] Why integer pence and basis points
- [ ] Precision, recall, line accuracy, auto-match rate, and their denominators
- [ ] Blocking and blocking recall
- [ ] Greedy vs Hungarian assignment, with a counterexample
- [ ] Subset-sum: why NP-complete, what pseudo-polynomial means, how your pruning and budget work
- [ ] Why more than one valid subset must go to a human
- [ ] Calibration: reliability diagram, why a score is not a probability
- [ ] How the auto-match threshold was chosen and why it is set for precision
- [ ] Why the LLM stage never auto-matches
- [ ] Prompt injection through bank descriptions
- [ ] Bain's six automation factors applied to reconciliation
- [ ] OAuth 2 authorization code flow and why Xero refresh tokens rotate
