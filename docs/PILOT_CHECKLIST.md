# Pilot checklist

Everything here is **pending**. It needs things only Rafael can get: the pilot business's permission and data, a Xero account, and an Anthropic API key. No result exists for any of these parts yet.

The three parts are independent. Part A gives the number for the CV. Parts B and C can be practised first, because they use fake data.

Run the commands in your own PowerShell window, in the project folder. For part A, do not ask Claude Code to run them or paste real rows into a chat.

## Part A. The pilot

### A1. Permission and questions (before touching any data)
- [ ] Get written permission from the owner. An email is enough. It should cover: one quarter of bank lines and bills, used on your PC only, and aggregate results on your CV and GitHub.
- [ ] Ask the accountant:
  - Is the pilot business an end user for the domestic reverse charge?
  - Is the CIS deduction rounded to the penny, or down to the pound?
  - Is retention calculated on net or on gross? Is it released in two halves?
- [ ] Check the answers against one real CIS statement. If the rounding or retention rule differs, change `expected.py`, add a test and a DECISIONS.md entry **before** looking at any results.

### A2. Bank file
- [ ] Download one quarter as CSV into `data/private/`.
- [ ] Look at the header row. If it does not fit a preset in `src/fernrec/ingest/csv_bank.py`, add one. Copy column names only.
- [ ] Check the date format. `03/04/2026` must be read as 3 April.

### A3. Ledger file
- [ ] Make `data/private/ledger.csv` in fernrec's layout. For an example, run `uv run fernrec synth` and open `data/synthetic/ledger.csv`.
- [ ] Required: LedgerId (any unique text), Kind (`bill`, `sales_invoice`, `bill_credit`, `sales_credit` or `tax_liability`), ContactName, Number, IssueDate and DueDate (YYYY-MM-DD), Net. Also fill VAT.
- [ ] For subcontractors, fill CISRate (20, 30 or 0), CISMaterials and RetentionRate (5 means 5%). Without them their payments will not match.
- [ ] Add one `tax_liability` row per monthly HMRC CIS payment.
- [ ] Leave AmountDue empty. A paid bill shows 0 there, which tells the matcher that no payment is expected, and a wrong balance can push the payment onto an identical unpaid bill (D-020). For the same reason, check part-paid bills by hand if you import from Xero, which always fills it.
- [ ] Check that every bill has been entered, against supplier statements if you can. A missing bill is the biggest known cause of wrong automatic matches, above all from suppliers who charge the same amount each month (`ROBUSTNESS.md`).
- [ ] Decide D-023 before you see any result.
- [ ] Include bills from before the quarter that were paid in it, and older bills whose retention was released in it.

### A4. Load it
Keep the database in `data/private/`, because it contains the real rows:

```powershell
$db = "data/private/pilot.db"
uv run fernrec ingest --bank data/private/bank.csv --ledger data/private/ledger.csv --format generic_uk --db $db
```

- [ ] There is no warning about balance breaks. A break means lines are missing or repeated.

### A5. Label by hand, before running the matcher
```powershell
uv run fernrec labels --db $db --out data/private/labels.csv
```

- [ ] Fill `ledger_id`. If one payment covers several bills, copy the row once per bill.
- [ ] If nothing in the ledger matches, leave `ledger_id` empty and fill `unmatched_reason` (`bank_fee`, `transfer`, `not_in_ledger`).
- [ ] Optional: fill `scenario` (exact, cis, cis_retention, batch and so on) for the breakdown by type.
- [ ] Label every line, at least 200 lines. The report refuses to run if one is missing. In Excel, save as "CSV UTF-8".
- [ ] A week later, label 50 of them again without looking. Write down how many differ.

### A6. Time the manual work
- [ ] The person who normally does the books reconciles 50 lines the usual way. Time it. Seconds / 50 goes into `.env` as `FERNREC_MANUAL_SECONDS_PER_LINE`.
- [ ] Ask how long a full month takes now. That is [A].

### A7. Run and freeze
- [ ] Note the commit (`git rev-parse --short HEAD`) and commit any rule changes first.

```powershell
uv run fernrec match --db $db
uv run fernrec report --truth data/private/labels.csv --db $db --title "Pilot, before review"
```

- [ ] Write down this **first** result, whatever it is.
- [ ] If you then change a rule or threshold, results on the same quarter are no longer a fair test. Tune on two months and report the third, or use another quarter.

### A8. Review
```powershell
uv run fernrec review --db $db
```

- [ ] The pilot business's usual person decides, not you. Set `FERNREC_REVIEWER` in `.env` first (a role, not a name).
- [ ] Work from the top without breaks. The page counts seconds since it last loaded, so a coffee break counts as review time.
- [ ] Press Ctrl+C to stop the page. Run the report command again. It now shows agreement and, from 10 decisions, minutes saved.
- [ ] Ask for feedback and write it in LOG.md without names or amounts.

### A9. Publish and clean up
- [ ] README: replace the pending pilot row. Give the quarter, the number of lines, the numerators and denominators.
- [ ] With 200 to 300 lines, give the uncertainty. No errors in 200 auto-matched lines still allows an error rate of up to about 1.5%.
- [ ] [B] is review time plus the time to handle what was not matched, measured over a month.
- [ ] Fill the CV bullet in CLAUDE.md section 1 from this run only. Never from synthetic results. Drop "Claude API" unless part C was used on this data, and drop "calibrated" unless you checked it on these labels.
- [ ] Do not commit anything from `data/private/`. Leave the pre-commit hook on.
- [ ] Delete the raw exports when the labels are final, and the database when you no longer need it.

## Part B. Xero Demo Company

`fernrec xero` has been tested only with fake responses. Expect to fix something.

- [ ] Create a free Xero account and open the Demo Company (UK).
- [ ] At developer.xero.com create a **web app** with redirect address `http://localhost:8765/callback`.
- [ ] Put the client id and secret in `.env` yourself. Leave the scopes as they are: all read-only.

```powershell
uv run fernrec xero --organisation "Demo Company (UK)" --db data/raw/demo.db
```

- [ ] Open the printed address and sign in. **Choose only the Demo Company**, never the pilot business's organisation.
- [ ] The browser ends on a page that does not load. That is expected. Copy its full address and paste it into the terminal straight away, because the code in it expires quickly.
- [ ] The command prints how many invoices and bills were stored. Compare that with Xero.
- [ ] Compare one invoice with the screen: contact, number, dates, net, VAT, total, amount due.
- [ ] Check three doubtful points: does AmountDue on a CIS bill already leave out the deduction (D-007)? Is a paid bill imported as open (D-019)? Is CurrencyRate the right way round for a foreign bill?
- [ ] Save one invoice response as `tests/fixtures/xero_invoice.json` and point the mapping test at it. Demo data is fake, but check it for anything about your account first.

**Known gap:** the import does not fill in CIS rate, materials or retention, and does not fetch credit notes. For the pilot use the ledger CSV, not this command.

The sign-in is saved in `data/private/xero_token.json`. Treat it as a password, and delete it when you finish.

## Part C. LLM comparison on synthetic data

This calls a paid API. Set a low spending limit in the Anthropic console first. It makes one call for each line left without a proposal: 26 calls for the data below.

- [ ] Put `ANTHROPIC_API_KEY` in `.env` yourself. Leave `FERNREC_LLM_ENABLED=false`, because the flag below turns it on for one run.

```powershell
uv run fernrec synth --seed 7 --stress
foreach ($name in "off", "on") {
  uv run fernrec ingest --bank data/synthetic/bank.csv --ledger data/synthetic/ledger.csv --db "data/processed/llm_$name.db"
}
uv run fernrec match --db data/processed/llm_off.db
uv run fernrec match --llm --db data/processed/llm_on.db
uv run fernrec review --db data/processed/llm_on.db
```

- [ ] Review the proposals marked "stage llm" without opening `truth.csv`. Then check them against it.
- [ ] Record in LOG.md: model name, calls, proposals made, how many were right, queue size with and without.
- [ ] What to expect: of those 26 lines, 20 are fees, transfers and similar with no match at all, and the other 6 mostly have a bill missing from the ledger. So this run tests whether the model **abstains**, not whether it finds matches. A useful result may be "it adds little", and that is worth reporting.
- [ ] Before sending any real pilot line to an LLM: get the owner's agreement for that specifically, and read the current Anthropic and Xero terms.
