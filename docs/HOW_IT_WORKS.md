# How it works

This page explains, without code, what the tool does to a sales sheet and how
each number in the workbook is calculated. The examples use four small
made-up files, invented for testing, so each figure can be checked with a
calculator: `tests/fixtures/synthetic_kpi_lines.csv` (18 product lines),
`tests/fixtures/synthetic_line_types.csv` (18 lines of every line type),
`tests/fixtures/synthetic_cancellations.csv` (11 lines with matched and
unmatched cancellations) and `tests/fixtures/synthetic_partial_cost.csv`
(7 lines where only some products have a unit cost). The tests assert exactly
these figures.

## 1. The input: one row per invoice line

A sales sheet has one row per product on an order (an "invoice line"). The
template columns are listed in `kpi-workbook template` (sheet "Columns"). The
ones that matter for the numbers are:

| column | meaning |
|---|---|
| order_id | the order or invoice number; an id starting with `C` is a cancellation |
| order_date | when the order was placed |
| customer_id | who bought; may be blank |
| quantity | units; negative means goods came back (return or cancellation) |
| unit_price | price per unit before tax |
| unit_cost | what one unit cost the shop (optional); needed for gross margin |

Files from other systems can be read through a column mapping. The UCI Online
Retail II file uses `Invoice`, `InvoiceDate`, `Price` and so on, and
`--mapping uci` renames them.

## 2. Checking the rows (validation)

Each row is checked before it is used. A row that breaks a rule is not used
and is copied to the **Rejected Rows** sheet with the sheet name, the row
number as seen in Excel, the column, an error code, the reason and how to fix
it. Nothing disappears without a trace: rows read = rows accepted + rows
rejected, and the program stops if that does not add up.

| code | rule | why it matters |
|---|---|---|
| E001 | a required column is missing | nothing can be calculated |
| E101 | a required value is blank | an order without an id or price cannot be counted |
| E102 | date not readable | `05/01/2024` could be 5 January or 1 May, so only `YYYY-MM-DD` is accepted |
| E103 | quantity not a whole number | you cannot sell 1.5 mugs |
| E104 | price or cost not a number | `£5.00` is text, not a number |
| E105 | quantity is zero | the line sells nothing |
| E106 | unit price is zero | in the UCI data these are stock write-offs, not sales |
| E107 | negative price or cost | returns are recorded as negative quantity, not negative price |
| E108 | exact duplicate of an earlier line | a copied row would double-count revenue |
| E109 | cancellation order with a positive quantity | a cancellation must take money off, not add it |
| W201 | customer_id blank (warning only) | the line still counts as revenue, but not for repeat customers |
| W202 | unit_cost blank on a product line, in a file that has a unit_cost column (warning only) | the line still counts as revenue, but is left out of gross margin |

On the committed UCI extract (18,969 real lines) the tool accepts 18,323 lines
and rejects 646: 133 zero-price lines (E106) and 513 exact duplicates (E108).
3,714 accepted lines have no customer ID (W201).

## 3. What kind of line is it? (line types)

Not every invoice line is a product. A shop's sales export also records the
postage it charged, discounts, manual corrections, fees it paid and test
entries, each as a line with a special product code. If they are all added up
as "sales", postage looks like goods sold and a bank charge lowers sales.

So every accepted line gets a **line type** from its product_id. Spaces are
trimmed, upper and lower case are treated the same (`m` = `M`), and the code
must match exactly (`POST2` is a product, not postage). Any code not in the
table is a product. The codes come from the full UCI file:

| line type | UCI codes (what they say in the file) | in net revenue? | why |
|---|---|---|---|
| product | every other code, e.g. `85123A` | yes | goods sold |
| postage | `POST` (POSTAGE), `DOT` (DOTCOM POSTAGE), `C2` (CARRIAGE) | yes, own column | the customer pays it, but for delivery, not goods |
| discount | `D` (Discount) | yes, own column | lowers what the customer pays |
| adjustment | `M`/`m` (Manual), `ADJUST`, `ADJUST2` (Adjustment by staff), `S` (SAMPLES), `B` (Adjust bad debt) | yes, own column | changes what the customer paid, but no product behind it |
| fee | `BANK CHARGES`, `AMAZONFEE` (AMAZON FEE), `CRUK` (CRUK Commission) | **no** | a cost the business pays, not a sale; belongs with expenses |
| test | `TEST001`, `TEST002` (This is a test product.) | **no** | not a real sale |

The workbook writes the type of each line in the `line_type` column of Clean
Data, and the **Line Types** sheet lists each type with its codes, whether it
counts in revenue, the reason, and how many lines and how much money it holds.

A sign still means the same thing inside each type: a postage line on a
cancellation (`C...`) is postage refunded, so the postage column goes down.

Worked example, `synthetic_line_types.csv`, January:

| order | product_id | quantity x price | type | lands in |
|---|---|---|---|---|
| O1 | P1 | 2 x 10.00 = 20.00 | product | gross sales |
| O1 | POST | 1 x 18.00 = 18.00 | postage | postage |
| O2 | P2 | 3 x 5.00 = 15.00 | product | gross sales |
| O2 | DOT | 1 x 4.50 = 4.50 | postage | postage |
| O2 | D | -1 x 2.00 = -2.00 | discount | discounts |
| O3 | BANK CHARGES | 1 x 15.00 = 15.00 | fee | fees (not revenue) |
| C1 | P1 | -1 x 10.00 = -10.00 | product | returns |
| C1 | POST | -1 x 18.00 = -18.00 | postage | postage (refund) |
| O4 | TEST001 | 5 x 4.50 = 22.50 | test | test lines (not revenue) |

Gross sales 35.00, returns -10.00, product revenue 25.00, postage
18.00 + 4.50 - 18.00 = 4.50, discounts -2.00, net revenue
25.00 + 4.50 - 2.00 = 27.50.
Orders = 2 (O1 and O2; O3 holds only a fee and O4 only a test line), so AOV =
35.00 / 2 = 17.50. Fees 15.00 and the test line 22.50 are shown but not added.
Had every line counted as a sale, January "revenue" would have been 65.00.

In February the file has a manual line `M` +30.00, an `ADJUST` credit -6.00
and a `SAMPLES` credit -8.00 (adjustments 16.00), Amazon fee -40.00 and CRUK
commission -12.00 (fees -52.00), postage `post` 5.00 and carriage `C2` 50.00
(postage 55.00) and two product lines of 10.00 each. Net revenue = 20.00 +
55.00 + 16.00 = 91.00; growth = 91.00 / 27.50 - 1 = +230.9%.

On the UCI extract 18,192 accepted lines are products, 88 postage, 6
discounts, 32 adjustments, 4 fees and 1 a test line.

## 4. Cancellations without a matching sale

A cancellation (an order id starting with `C`) or a return takes money off
revenue. Usually the sale it undoes is in the same file, and the two cancel
out. But a file for one period, say this year, can hold a cancellation of a
sale made last year. That sale is not in the file, so the cancellation lowers
this year's revenue with nothing to offset it. The owner should know how much
of the returns figure is like that.

**Which lines are checked.** Product lines with a negative quantity: the same
lines that make up "returns and cancellations". Postage refunds, discounts,
adjustments and fees are not checked, because no product sale is behind them.

**The rule.** A cancellation is matched by earlier sales (product lines with a
positive quantity) of the same product_id to the same customer_id, dated on or
before the cancellation. The price may differ. Each unit sold can be cancelled
only once: the tool goes through the lines in date order and keeps, for each
customer and product, how many sold units are still available. A cancellation
uses up those units.

| status | meaning |
|---|---|
| matched | earlier sales cover all its units |
| partly matched | earlier sales cover some of its units |
| unmatched | no earlier units left to cover it |
| no customer | customer_id is blank, so it cannot be checked |

**Value without a matching sale** = units not covered x the cancellation's
unit price, added up over unmatched and partly matched lines. It is negative,
like the cancellations. Lines with no customer ID are added up separately.

Worked example, `synthetic_cancellations.csv`:

| order | date | customer | product | quantity x price | units still available before | status | value without a sale |
|---|---|---|---|---|---|---|---|
| O1 | 01-05 10:00 | A | P1 | 3 x 10.00 (sale) | | | |
| C4 | 01-05 15:00 | B | P2 | -1 x 5.00 | 0 (B buys P2 only on 01-06) | unmatched | -5.00 |
| O2 | 01-06 | B | P2 | 2 x 5.00 (sale) | | | |
| C1 | 01-10 | A | P1 | -2 x 10.00 | 3 from O1, 1 left after | matched | 0 |
| C1 | 01-10 | A | POST | -1 x 18.00 | postage, not checked | | |
| C2 | 01-12 | A | p1 | -2 x 10.00 | 1 (case ignored: p1 = P1) | partly matched | -10.00 |
| C3 | 01-15 | B | P1 | -1 x 10.00 | 0 (only A bought P1) | unmatched | -10.00 |
| C5 | 02-02 | blank | P1 | -1 x 10.00 | cannot be checked | no customer | (-10.00 apart) |
| O3 | 02-05 16:00 | C | P3 | 4 x 2.50 (sale) | | | |
| C6 | 02-05 16:00 | C | P3 | -4 x 2.50 | 4 from O3 (same minute counts) | matched | 0 |
| C7 | 02-10 | B | P2 | -2 x 4.50 | 2 from O2 (price differs) | matched | 0 |

7 lines checked: 3 matched, 1 partly matched, 2 unmatched, 1 without a
customer. Value without a matching sale = -5.00 - 10.00 - 10.00 = -25.00.
Note C2: A bought 3 units of P1, C1 already cancelled 2, so only 1 of C2's 2
units is covered. Without the "each unit only once" rule C2 would wrongly look
fully matched.

The workbook lists every line that is not fully matched on the **Unmatched
Cancellations** sheet (with its status, matched and unmatched units, and
`unmatched_value = -unmatched_units x unit_price` as a formula), and the
Dashboard's data-quality block shows the counts and the value. Net revenue is
not changed: the cancellation is real money given back. The check tells the
reader how much of it belongs to sales outside the file.

On the committed UCI extract 339 product cancellation lines are checked: 21
matched, 1 partly matched, 317 unmatched, -6,642.62 without a matching sale.
That is high because the extract keeps 1 invoice in 50, so the sale a
cancellation undoes is usually not in it. On the full file each year sheet is
a real period: 1,424 unmatched and 82 partly matched of 9,560 lines in
2009-2010 (-26,446.32), and 1,052 unmatched and 56 partly matched of 8,668 in
2010-2011 (-23,847.32).

## 5. The KPIs, with a worked example

The example in this section, `synthetic_kpi_lines.csv`, holds only product
lines, so product revenue and net revenue are the same there.

**Line amount** = quantity x unit price. A return has a negative amount.

**Gross sales** for a month = the sum of amounts on product lines with a
positive quantity.
January in the example: order O1 = 2 x 10.00 + 1 x 5.50 = 25.50; O2 = 3 x 10.00
= 30.00; O3 = 4 x 2.50 = 10.00. Gross sales = 65.50.

**Returns and cancellations** = the sum of amounts on product lines with a
negative quantity. January: cancellation C1 = -1 x 10.00 = -10.00.

**Product revenue** = gross sales + returns = 65.50 + (-10.00) = 55.50.

**Net revenue** = product revenue + postage + discounts + adjustments. Here
there are none of those, so net revenue = 55.50. Fees and test lines are
never added.

**Orders** = how many different order ids have at least one sold product line
in the month. January: O1, O2, O3 = 3. A cancellation is not a new order, and
neither is an invoice that holds only postage, a fee or a test line.

**Average order value (AOV)** = gross sales / orders = 65.50 / 3 = 21.83.
We divide gross sales, not net revenue, because AOV describes the size of an
order when it is placed; postage is not part of the basket. If a month has no orders, AOV is shown as `n/a`
rather than 0, because there is nothing to average.

**Month-over-month growth** = this month's net revenue / last month's net
revenue - 1.
February net revenue is 93.00, so growth = 93.00 / 55.50 - 1 = 0.6757, i.e.
+67.6%. March: 41.50 / 93.00 - 1 = -55.4%.
If last month's net revenue was zero or negative, growth is `n/a`: dividing by
zero is impossible and dividing by a negative number gives a misleading sign.
In the example April has only a cancellation (net -10.00), May has no sales at
all (0.00), so growth for May and for June is `n/a`. May still appears as a
row with zeros, so June is compared with May and not with April.

Totals for the whole example: gross sales 235.00, returns -45.00, net revenue
190.00, 10 orders, AOV 235.00 / 10 = 23.50.

## 6. Gross margin, only where the cost is known

Revenue says how much came in; **gross margin** says how much of it is left
after paying for the goods. It needs the cost of each unit, the `unit_cost`
column. The tool never guesses a cost: a line without one is left out of the
margin, and the workbook says how much of sales the margin covers.

Only product lines count. Postage, fees and adjustments have no cost of goods
in the data, so a cost typed on a postage line is ignored.

**Revenue with unit cost** = the sum of amounts on product lines that have a
unit cost.

**Cost of goods** = quantity x unit cost on those same lines. A return has a
negative quantity, so its cost comes back off: the goods went back on the
shelf.

**Gross margin** = revenue with unit cost - cost of goods.

**Margin %** = gross margin / revenue with unit cost. It is `n/a` when that
revenue is zero or negative: a month with only returns has no margin rate.

**Cost coverage** = gross sales on product lines with a unit cost / gross
sales. It is the share of sales the margin speaks for. At 100% the margin is
the whole shop's; at 55.6% it describes just over half of sales, and the rest
is unknown, not zero. Coverage uses gross sales (sold lines only) so it is
always between 0% and 100%.

Worked example, `synthetic_partial_cost.csv` (made up). P1 costs 6.00 and P3
18.00; P2 has no cost on any line, and each P2 line gets warning W202.

| month | line | amount | cost of goods | has cost? |
|---|---|---|---|---|
| Jan | O1 P1 2 x 10.00 | 20.00 | 2 x 6.00 = 12.00 | yes |
| Jan | O1 POST 1 x 5.00 | 5.00 | (postage: ignored) | - |
| Jan | O2 P2 3 x 4.00 | 12.00 | - | no |
| Jan | C1 P1 -1 x 10.00 | -10.00 | -1 x 6.00 = -6.00 | yes |
| Feb | O3 P2 5 x 4.00 | 20.00 | - | no |
| Feb | O4 P3 1 x 30.00 | 30.00 | 18.00 | yes |
| Mar | O5 P2 2 x 4.00 | 8.00 | - | no |

- January: revenue with cost = 20.00 - 10.00 = 10.00, cost of goods
  = 12.00 - 6.00 = 6.00, gross margin = 4.00, margin % = 4.00 / 10.00 = 40%.
  Gross sales are 20.00 + 12.00 = 32.00, of which 20.00 has a cost, so
  coverage = 20.00 / 32.00 = 62.5%.
- February: revenue with cost 30.00, cost 18.00, margin 12.00, margin 40%,
  coverage 30.00 / 50.00 = 60%.
- March: only a P2 line. Revenue with cost 0, margin 0, margin % `n/a`,
  coverage 0%.
- Whole file: margin 16.00 on revenue with cost 40.00 (cost 24.00), margin
  40%, coverage 50.00 / 90.00 = 55.6%.

Why not use all product revenue (80.00) as the base? Margin 16.00 / 80.00
would say 20%, as if the P2 goods had cost nothing to buy (or everything).
Leaving them out and stating coverage is the honest answer.

On `synthetic_kpi_lines.csv` every line has a cost, so coverage is 100%:
January cost of goods = 2 x 6.00 + 1 x 3.00 + 3 x 6.00 + 4 x 1.00 - 1 x 6.00
= 31.00, margin 55.50 - 31.00 = 24.50, margin % 44.1%. Whole file: cost
110.00, margin 80.00 on 190.00, 42.1%.

**When there is no cost at all**, as in the UCI data, the five margin cells on
Monthly and Dashboard read `not available: no cost data`, and `build` prints
`gross margin: not available: no cost data`. They are not 0 and not 100%:
both would be invented numbers.

## 7. Computed twice: SQL and spreadsheet formulas

The tool calculates each KPI in SQL (an in-memory SQLite database) and also
writes the workbook so that Excel or Google Sheets calculates it again with
ordinary formulas:

- **Clean Data**: one row per accepted line, with its `line_type`. `amount`
  is `=quantity*unit_price`. `order_count` is 1 on the first sold product line
  of each order in a month, else 0, so adding it up counts orders. When the
  file has costs, `cost_amount` is `=IF(ISNUMBER(unit_cost),quantity*unit_cost,"")`
  and `amount_with_cost` is `=IF(ISNUMBER(unit_cost),amount,"")`; the empty
  text on lines without a cost is skipped by SUMIFS.
- **Monthly**: gross sales is
  `=SUMIFS(amount, month, this month, line_type, "product", quantity, ">0")`,
  returns the same with `"<0"`, product revenue `=gross+returns`, postage
  `=SUMIFS(amount, month, this month, line_type, "postage")` and the same for
  discounts, adjustments, fees and test lines; net revenue `=product revenue +
  postage + discounts + adjustments`, orders `=SUMIFS(order_count, month,
  this month)`, AOV `=IF(orders=0,"n/a",gross/orders)` and growth
  `=IF(previous net<=0,"n/a",net/previous net-1)`. Revenue with unit cost is
  `=SUMIFS(amount_with_cost, month, this month, line_type, "product")`, cost
  of goods the same over `cost_amount`, gross margin `=revenue with cost -
  cost of goods`, margin % `=IF(revenue with cost<=0,"n/a",margin/revenue with
  cost)` and coverage `=IF(gross=0,"n/a",SUMIFS(amount_with_cost, month, this
  month, line_type, "product", quantity, ">0")/gross)`.
- **Line Types**: lines `=COUNTIF(line_type, this type)` and amount
  `=SUMIFS(amount, line_type, this type)`.
- **Dashboard**: totals add up the Monthly sheet.

Because they are live formulas, a reader can click any KPI cell and follow it
back to the lines it came from.

**Do the two agree?** `kpi-workbook reconcile` checks it. A file saved by the
tool holds formulas but no results, so the check first opens it in LibreOffice
without a window, recalculates everything and saves a calculated copy. Then it
reads each KPI cell and compares it with the SQL number:

- Monthly: 17 cells per month (gross sales, returns, product revenue,
  postage, discounts, adjustments, net revenue, orders, AOV, growth, fees,
  test lines, revenue with unit cost, cost of goods, gross margin, margin %,
  cost coverage). The example has 6 months, so 102 cells.
- Dashboard: the same 17 KPIs for the whole period (growth: the latest month).
- Line Types: lines and amount for each of the 6 types, 12 cells.
  In total 102 + 17 + 12 = 131 cells.
- Two numbers match when they differ by at most 0.005, half a penny. Adding
  thousands of amounts with decimals can leave tiny rounding differences such
  as 0.000000000003; those are not real disagreements. A difference of one
  penny is.
- `n/a` matches only `n/a`. If SQL says April's AOV is undefined (no orders)
  and the workbook shows 0, that is a mismatch: the formula would be hiding
  a missing value. Without cost data the margin cells must say
  `not available: no cost data`; a bare `n/a` or a 0 there is a mismatch.
- Every cell of every sheet is also checked for spreadsheet errors: `#REF!`
  (a formula points at a cell that does not exist), `#DIV/0!` (division by
  zero) and `#VALUE!` (arithmetic on text).

In the example, January's gross sales cell calculates to 65.50 and SQL says
65.50; AOV 65.50 / 3 = 21.83 in both; May's growth is `n/a` in both;
January's gross margin is 24.50 in both. All 131 cells match and no error
cells are found. On the line-type example all 63 cells match
(2 months x 17 + 17 + 12), so each line landed in the same column in SQL and
in the workbook. On the partly costed example all 80 match (3 x 17 + 17 + 12).
On the UCI extract all 454 cells match (25 months x 17 + 17 + 12), the 130
margin cells among them each reading `not available: no cost data`. If any
cell differs, the command lists it and ends with exit code 4, so CI fails.

## 8. Safety of text cells

A cell that starts with `=`, `+`, `-` or `@` would normally be read by Excel as
a formula. A sales file could contain such text in a product description. The
tool always writes text from the input as plain text, so it is shown exactly
as typed and never runs.

## 9. What the tool does not do yet

Repeat-customer rate, the cash view, charts, unusual-month flags
and the test of the flag rules on Census data are planned in
`docs/ROADMAP.md`. They are not in this version, and no result for them is
claimed.
