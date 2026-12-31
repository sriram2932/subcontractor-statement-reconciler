# subcontractor-statement-reconciler

I reconcile a subcontractor's statement against our certified records, line by line, and flag every difference with a likely reason.

Anyone who has done this by hand knows the shape of it. Two spreadsheets, mostly the same lines, and the argument is always in the few rows that do not match. A variation claimed before it was approved. Materials on site claimed at full invoice value when we certified 80 percent. A contra charge the subcontractor never saw. A line typed twice. This tool finds those rows, sorts them biggest first, and says what probably caused each one, so the phone call starts from facts.

Standard library only. No dependencies, no API keys, nothing leaves your machine.

## What it does

- Matches statement lines to certified records by reference, ignoring case, spaces and hyphens, so `S-001`, `s 001` and `S001` are the same line.
- Classifies every line: agreed, overclaimed, underclaimed, claimed but not certified, certified but not claimed, possible match under a different reference, or duplicate.
- Explains each difference where it can. A difference that is exactly 5 or 10 percent of the claimed amount looks like retention treated differently on the two sides. Exactly 9 percent looks like GST on one side only. Materials, variations and contra charges each get their own note.
- Flags duplicate references on either side and leaves the extra copy out of the totals, so a typing slip does not inflate the argument.
- Spots lines that are probably the same work under different references, by comparing descriptions word by word. It reports them as possible matches for a person to confirm. It never reconciles them quietly, because two similar lines of formwork are not automatically the same line.
- Totals both sides, the difference, the agreed value and the value in dispute. With a payments file, it also gives certified and not yet paid.
- Outputs a text or Markdown report, JSON for anything downstream, and an exceptions CSV you can send back to the subcontractor.

## How the money works

All money is Decimal, rounded to cents. Deductions are negative: contra charges, retention and advance recovery reduce the total. If a deduction shows up positive, or a work line shows up negative, you get a warning rather than a silent fix, because a contra reversal is a real thing and somebody should look at it.

Amounts in the CSV can be written the way spreadsheets write them: `1234.50`, `1,234.50`, `$1,234.50`, `SGD 1,234.50`, `-1,234.50`, or `(1,234.50)` for a negative. Bad rows stop the run and name the row. A reconciliation built on a silently dropped line is worse than none.

Amounts within the tolerance count as agreed. The default tolerance is one cent. Raise it with `--tolerance` if your certificates round to whole dollars.

The value in dispute counts each difference once: the gap on mismatched lines, plus the full amount of lines that appear on one side only. Duplicates are reported but not counted in the dispute value, since they are already out of the totals.

## Input files

Statement CSV, one row per line the subcontractor claims:

```csv
ref,description,category,amount_claimed,date
S-001,Formwork to ground floor columns and walls,work,184900.00,2027-03-31
```

Certified records CSV, the same shape with `amount_certified`. Categories are `work`, `variation`, `materials`, `daywork`, `contra`, `retention`, `advance` and `other`. The date column is optional.

Payments CSV, optional, for the outstanding figure:

```csv
date,ref,amount,method
2027-03-15,PAY-02,120000.00,bank transfer
```

Both files should cover the same basis, either the same period or both cumulative to date. Mixing the two is the classic way to manufacture a difference that does not exist, and the report will not save you from it.

## Sample data

The sample is a made up formwork subcontract on the same fictional 4-storey residential block with 48 units that I use across my QS repos. The statement and records are cumulative to 31 March 2027. Every common difference is in there once, so you can see each status.

Real output on the sample:

- Total claimed SGD 619,300.00 against total certified SGD 418,325.00, a difference of SGD 200,975.00.
- Almost all of it is one line: S-008, formwork to the second floor slab, claimed at SGD 198,000.00 and not certified yet. That is a timing difference, not an argument, and the report says so.
- Materials on site claimed at SGD 32,750.00, certified at SGD 26,200.00, which is 80 percent of invoice value. Difference SGD 6,550.00.
- A variation claimed at SGD 18,400.00 against SGD 16,250.00 approved. Difference SGD 2,150.00.
- Retention and a crane hire contra both deducted harder in our records than the statement allows, SGD 1,575.00 and SGD 450.00.
- One line underclaimed by SGD 100.00. The subcontractor claimed less than we certified, which happens more often than people admit.
- Two lines certified but never claimed: an approved variation of SGD 9,500.00 they left off, and a backcharge of SGD 1,850.00 they have probably not seen.
- Formwork ties and spacers at SGD 3,450.00 on both sides, but as INV-114 on the statement and S-011 in our records. Reported as a possible match, not reconciled.
- The daywork line appears twice on the statement. The duplicate is flagged and kept out of the claimed total.
- Three lines agree, net agreed value SGD 207,300.00. That figure is net, so the agreed advance recovery of SGD 10,000.00 pulls it down.
- Value in dispute SGD 220,175.00. Payments to date SGD 270,000.00, so certified and not yet paid is SGD 148,325.00.

The generated reports are in `examples/`, so you can read the output before running anything.

## Run it

You need Python 3.10 or later. Nothing to install.

```bash
# Full reconciliation on the sample data
python3 -m subcontractor_statement_reconciler reconcile \
  --statement data/statement.csv \
  --records data/certified_records.csv \
  --payments data/payments.csv

# Totals only
python3 -m subcontractor_statement_reconciler summary \
  --statement data/statement.csv \
  --records data/certified_records.csv \
  --payments data/payments.csv

# Exceptions CSV to send back to the subcontractor
python3 -m subcontractor_statement_reconciler exceptions \
  --statement data/statement.csv \
  --records data/certified_records.csv \
  --out exceptions.csv

# Markdown or JSON, to a file
python3 -m subcontractor_statement_reconciler reconcile \
  --statement data/statement.csv \
  --records data/certified_records.csv \
  --format markdown --out report.md

# Regenerate the example reports
python3 scripts/demo.py
```

Exit codes: 0 when every line agrees within tolerance, 1 when there are differences to sort out, 2 when an input file cannot be trusted. That makes it easy to drop into a month end checklist script.

## Tests

```bash
python3 -m unittest discover -s tests
```

61 tests, standard library unittest, and they also run under pytest. They cover money and date parsing, bad input handling, every status, the percentage hints, duplicates, possible matches, the reports, the CLI exit codes, and the exact sample figures quoted above.

## Honest scope

This checks figures against figures. It cannot tell you whether the work was actually done, whether a variation should have been approved, or whose measurement is right. The hints are likely reasons, not findings. A difference of exactly 9 percent usually is GST, but usually is doing real work in that sentence.

Description matching is word overlap, nothing clever. It will miss a possible match where the two sides describe the same work in completely different words, and it can pair lines that merely sound alike. That is why possible matches stay exceptions until a person confirms them.

There is no PDF or Excel reading. Export the statement to CSV first. In my experience that export is also where half the formatting problems show themselves, so it is not wasted effort.

## Why I built it

Statement reconciliation is unglamorous QS work that eats an afternoon every month and decides whether a subcontractor gets paid on time. I wanted the afternoon back, and I wanted the differences explained in plain words instead of highlighted cells. It sits next to my progress claim tracker and claim letter generator: those certify and write the letter, this one settles the argument afterwards.

## Licence

MIT. See LICENSE.
