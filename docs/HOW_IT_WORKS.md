# How it works

This page explains, without code, what the tool does to a sales sheet and how
each number in the workbook is calculated. The examples use four small
made-up files, invented for testing, so each figure can be checked with a
calculator: `tests/fixtures/synthetic_kpi_lines.csv` (18 product lines),
`tests/fixtures/synthetic_line_types.csv` (18 lines of every line type),
`tests/fixtures/synthetic_cancellations.csv` (11 lines with matched and
unmatched cancellations), `tests/fixtures/synthetic_partial_cost.csv`
(7 lines where only some products have a unit cost) and
`tests/fixtures/synthetic_repeat_customers.csv` (14 lines, 5 of them without a
customer ID) and `tests/fixtures/synthetic_yoy_partial.csv` (15 lines, one a
month from mid-January 2023 to 10 March 2024), and for the cash view
`tests/fixtures/synthetic_cash_sales.csv` (7 lines, January to March 2024)
with `tests/fixtures/synthetic_cash_expenses.csv` (13 expense rows, 7 of them
broken on purpose). Section 9 ends with
`tests/fixtures/synthetic_illustration_shop.xlsx`, a made-up shop in the
.xlsx template with costs and expenses, to show margin and cash together.
The tests assert exactly these figures.

Each section below uses its own file. To follow one file through every step
at once, from the rejected rows to the flagged month, read
[WORKED_EXAMPLE.md](WORKED_EXAMPLE.md): 12 made-up rows, every figure worked
out by hand.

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
| E110 | expense amount zero or negative (Expenses sheet) | an expense is money paid out; a refund typed as -5.00 would quietly add cash |
| E111 | expense date outside the data period (Expenses sheet) | the cash view has no month to put it in |
| E112 | order date after the run date | a sale cannot happen in the future; often a wrong year or swapped day and month |
| E113 | order date before the `--from` date | the line belongs to an earlier report |
| E114 | date sent as an Excel serial number, such as `45352` | the number is a date only if you know which date system the file used |
| E115 | number with a decimal comma, such as `2,50` | `2,50` is 2.50 in Germany, but `1,234` is 1,234 in the UK, so the tool does not guess |
| E116 | quantity, price, cost or expense amount of 10^15 (1,000,000,000,000,000) or more | Excel keeps only 15 significant digits, so such a number is a misread value (a barcode in the quantity column, or `1e30`), never a real sale |
| W201 | customer_id blank (warning only) | the line still counts as revenue, but not for repeat customers |
| W202 | unit_cost blank on a product line, in a file that has a unit_cost column (warning only) | the line still counts as revenue, but is left out of gross margin |

**Dates and numbers from other systems (E112 to E115).** Worked example, the
made-up file `tests/fixtures/synthetic_strict_rows.csv` checked with
`kpi-workbook validate tests/fixtures/synthetic_strict_rows.csv --run-date
2024-06-30 --from 2024-01-01`:

- `2024-07-01` is one day after the run date: E112. `2024-06-30 18:00` is on
  the run date and is kept.
- `2023-12-31` is one day before `--from`: E113. `2024-01-01` is kept.
- `45352` in the date column is E114. Excel stores a date as the number of
  days since 30 December 1899, so 45292 is 1 January 2024 and 45352 is 60
  days later (31 in January, 29 in February 2024), 1 March 2024. The message
  shows that reading, but the row is not used: a Mac file using Excel's 1904
  date system would mean a date 1,462 days later. Only numbers from 25569
  (1970-01-01) to 73050 (2099-12-31) are read as serials; `20240305` is
  E102.
- `2,50` as a price and `1,00` as a cost are E115. `1,234` is E104, because
  with three digits after the comma it is a UK thousands separator.

10 rows read = 3 accepted + 7 rejected, as always.

**Numbers too large to be real (E116).** A cell holding `1e30` is a valid
number to a computer, and in the quantity column it is even a whole number,
so it passed every other check. Before E116 it stopped the whole build with
an error (the database cannot store a whole number that big), and a price of
`1e308` was accepted and made net revenue print as `inf`. The limit is 10^15
because Excel keeps 15 significant digits: `999999999999999` (fifteen nines)
is still kept, `1000000000000000` is rejected. The largest real quantity on
the full UCI sheets is 80,995 and the largest price 53,594.36, so no real
line comes near it. The sign does not matter: a cancellation of `-1e15`
units is E116 too.

Rows of the optional Expenses sheet (section 9) are checked the same way:
a blank date, category or amount is E101, an unreadable date E102, an amount
that is not a number E104 (E115 with a decimal comma, E116 when 10^15 or
more), a date sent as a
serial number E114, a row identical to an earlier one E108, plus E110
and E111 above. Expense rows read = accepted + rejected too, and rejected
expense rows are listed on the same Rejected Rows sheet.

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
Growth is also `n/a` when this month or last month is partial (section 8).
The example's lines run from 3 January to 6 June; the figures above treat it
as the whole first half of 2024 (`--period-start 2024-01-01 --period-end
2024-06-30`). Without that, January and June are partial and February's
growth is `n/a` too.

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

## 7. Repeat customers, and the revenue without a customer

A **repeat-customer rate** answers "do people come back?". It can only count
people the data can name, so a line with a blank `customer_id` (warning W201,
for example a guest checkout or a till sale) is outside it. The tool therefore
always writes a second number beside the rate: how much net revenue sits on
lines without a customer ID. A 60% repeat rate means little if a fifth of the
money cannot be tied to anyone.

**Customers in a month** = the distinct customer_ids that bought at least one
product in that month (a product line with quantity above 0). Two orders by
the same customer in a month count once. A customer who only returned goods
did not buy, so is not counted.

**Repeat customers in a month** = those customers who also bought in an
earlier month of the file.

**Repeat-customer rate** = repeat customers / customers. It is `n/a` in the
first month of the file, because there is no earlier month to look in (0%
would claim nobody came back), and in a month with no customers.

**Overall**: customers = every customer_id that bought at least once;
repeat customers = those who bought in two or more different months; rate =
repeat / customers.

**Net revenue without customer ID** = net revenue (products, postage,
discounts, adjustments) on lines with a blank customer_id. Fees and test lines
are not revenue, so they are left out here too. **Share** = that / net
revenue; `n/a` when net revenue is zero or negative. A share can be negative
when credits without a customer ID outweigh sales without one in that month.

Worked example, `synthetic_repeat_customers.csv` (made up):

| month | line | customer | amount | counts as |
|---|---|---|---|---|
| Jan | O1 P1 2 x 10.00 | A | 20.00 | A buys |
| Jan | O1 POST | A | 5.00 | postage |
| Jan | O2 P2 1 x 8.00 | A | 8.00 | A again: still one customer |
| Jan | O3 P1 3 x 10.00 | (blank) | 30.00 | no customer ID |
| Jan | O3 POST | (blank) | 5.00 | no customer ID, postage is revenue |
| Feb | O4 P1 1 x 10.00 | B | 10.00 | B buys |
| Feb | C1 P2 -1 x 8.00 | C | -8.00 | a return: C did not buy |
| Feb | O5 BANK CHARGES | (blank) | 15.00 | a fee: not revenue |
| Mar | O6 P1 1 x 10.00 | A | 10.00 | A bought in January: repeat |
| Mar | O7 P2 2 x 8.00 | B | 16.00 | B bought in February: repeat |
| Mar | O8 P1 1 x 10.00 | D | 10.00 | D is new |
| Mar | O9 M | (blank) | 4.00 | adjustment, no customer ID |
| Apr | O10 P2 1 x 8.00 | (blank) | 8.00 | no customer ID |
| Apr | C2 P1 -1 x 10.00 | D | -10.00 | a return: D did not buy |

| month | customers | repeat | rate | net revenue | without ID | share |
|---|---|---|---|---|---|---|
| Jan | 1 (A) | 0 | n/a (first month) | 68.00 | 35.00 | 51.5% |
| Feb | 1 (B) | 0 | 0% | 2.00 | 0.00 | 0% |
| Mar | 3 (A, B, D) | 2 (A, B) | 66.7% | 40.00 | 4.00 | 10.0% |
| Apr | 0 | 0 | n/a (no customers) | -2.00 | 8.00 | n/a (net below 0) |
| whole file | 3 (A, B, D) | 2 (A, B) | 66.7% | 108.00 | 47.00 | 43.5% |

February's rate is 0%, not `n/a`: there was an earlier month, and B was not in
it. C is not a customer anywhere, because C only returned goods.

On `synthetic_kpi_lines.csv`: 4 customers (A, B, C, D), 2 repeat (A bought in
January, February and June; B in January and March), rate 50%; net revenue
without customer ID 10.00 + 5.50 = 15.50 of 190.00, 8.2%.

On the real UCI extract: 585 customers, 89 repeat, 15.2%, with 42,006.56 of
420,442.17 net revenue (10.0%) on lines without a customer ID. On the full
year sheets the rate is 63.4% (2009-2010) and 62.2% (2010-2011). The extract
is low because it keeps only 1 invoice in 50, so most of a customer's other
purchases are not in it. "Repeat" always means repeat inside the file.

## 8. Partial months and year-over-year growth

**Why it matters.** The UCI file ends on 9 December 2011. December 2011 holds
9 days of sales, November 30. On the full 2010-2011 year sheet, November's net
revenue is 1,474,189.80 and December's 463,227.46, so plain month-over-month
growth says -68.6%: a collapse. Per day, December took 463,227.46 / 9 =
51,469.72 and November 1,474,189.80 / 30 = 49,139.66, so December was in fact
4.7% busier a day. The drop is in the calendar, not in the business.

**The data period** runs from the first order date in the file to the last
one. If the analyst knows the export covers more (for example the whole of
January although the first sale was on the 3rd), they state it with
`--period-start` and `--period-end`. A stated period may be longer than the
data, never shorter: a period that would leave out a line is refused.

**Days covered** for a month = the days of that month inside the period:
the earlier of month end and period end, minus the later of month start and
period start, plus 1. **A month is partial** when its days covered are fewer
than its days. Only the first and the last month of a file can be partial;
every month in between is covered in full.

**Year-over-year growth** = this month's net revenue / net revenue of the
same month one year earlier - 1. It answers "are we bigger than a year ago?"
without the seasonal swing that month-over-month growth carries (a giftware
shop's November is always bigger than its January).

Both growth measures are `n/a` when either of the two months is partial, or
when the earlier month's net revenue is zero or negative. Year-over-year
growth is also `n/a` when the file does not reach back 12 months. Partial
months are still shown with their real revenue and labelled `partial` (and
shaded) in the Monthly sheet; they are only kept out of comparisons.

**Worked example**, `synthetic_yoy_partial.csv`: the first line is on
16 January 2023 and the last on 10 March 2024.

| month | net revenue | days covered | status | month-over-month | year-over-year |
|---|---|---|---|---|---|
| 2023-01 | 20.00 | 16 of 31 | partial | n/a (first month) | n/a (no year before) |
| 2023-02 | 40.00 | 28 of 28 | full | n/a (January partial) | n/a (no year before) |
| 2023-03 | 50.00 | 31 of 31 | full | 50 / 40 - 1 = +25.0% | n/a (no year before) |
| 2023-12 | 100.00 | 31 of 31 | full | 100 / 60 - 1 = +66.7% | n/a (no year before) |
| 2024-01 | 30.00 | 31 of 31 | full | 30 / 100 - 1 = -70.0% | n/a (2023-01 partial) |
| 2024-02 | 50.00 | 29 of 29 | full | 50 / 30 - 1 = +66.7% | 50 / 40 - 1 = +25.0% |
| 2024-03 | 15.00 | 10 of 31 | partial | n/a (partial) | n/a (partial) |

(April to October 2023 are 50.00 each, November 60.00.) Without the partial
rule, March 2024 would show -70.0% against February and January 2024 +50.0%
against a January 2023 that had only 16 days. The Dashboard reports growth
for the **latest full month**, here February 2024: +66.7% month over month,
+25.0% year over year. With `--period-start 2023-01-01 --period-end
2024-03-31` every month is full and those comparisons are made.

On the six-month example of section 5 there is no month 12 months earlier, so
every year-over-year cell is `n/a`.

## 9. Cash in, cash out and the running balance

**Why it matters.** An owner asks "how much cash do we have?", and revenue
does not answer it: rent and stock are paid whatever was sold. The cash view
is a simple month-by-month picture, not a set of accounts.

**What it needs.** Two inputs that a sales export does not contain:

- an **Expenses sheet** with one row per payment: `date`, `category` (your
  own words: rent, stock, wages), `amount` (positive, money paid out) and an
  optional `description`. It is a sheet named `Expenses` in the .xlsx
  template (`kpi-workbook template` writes it empty), or a separate file
  given with `--expenses`;
- the **opening balance**: the cash in the bank at the start of the period,
  given with `--opening-balance 500`.

**The definitions**, per month:

- cash in = net revenue of the month. Sales are taken as paid in the month
  of the order, because the file says nothing about credit terms. Refunds
  of returns lower it. Fee and test lines are not counted, as they are not
  in net revenue; a real bank charge belongs on the Expenses sheet.
- cash out = the expense amounts dated in the month.
- net cash flow = cash in - cash out.
- opening balance = the stated opening balance in the first month, then the
  closing balance of the month before.
- closing balance = opening balance + net cash flow.

**Not available, with the reason.** Cash in can always be shown. Without
expense data, cash out, net cash flow and both balances read
`not available: no expense data`; with expenses but no opening balance, the
two balances read `not available: no opening balance` (cash out and net
cash flow are still shown). With neither, the balances read
`not available: no expense data or opening balance`. A balance of 0 would be
a claim, and the tool cannot make it. The UCI file has no expenses, so on
it only cash in (equal to net revenue, 420,442.17) is shown.

**An expense must fall inside the data period** (E111). The sample's first
sale is on 5 January, so rent paid on 1 January is outside the period taken
from the sales. If the files cover the whole of January, say so with
`--period-start 2024-01-01`; the tool does not stretch the period to fit the
expenses, because that would change which sales months count as partial.

**Worked example**, `synthetic_cash_sales.csv` with
`synthetic_cash_expenses.csv`, the period stated as 1 January to 31 March
2024 and an opening balance of 500:

    kpi-workbook build tests/fixtures/synthetic_cash_sales.csv --expenses tests/fixtures/synthetic_cash_expenses.csv --period-start 2024-01-01 --period-end 2024-03-31 --opening-balance 500 -o out/cash.xlsx

Sales: January 10 x 20 + 5 x 20 - 1 x 20 (a return) = 280; February
4 x 25 + 5 postage = 105; March 15 x 20 = 300 (a -2.50 bank charge is a fee
line and not in cash in). Expenses: January rent 150 + stock 80 = 230;
February rent 150 + wages 60 = 210; March rent 150 + stock 45.50 = 195.50.

| month | cash in | cash out | net cash flow | opening balance | closing balance |
|---|---|---|---|---|---|
| 2024-01 | 280.00 | 230.00 | 280 - 230 = 50.00 | 500.00 | 500 + 50 = 550.00 |
| 2024-02 | 105.00 | 210.00 | 105 - 210 = -105.00 | 550.00 | 550 - 105 = 445.00 |
| 2024-03 | 300.00 | 195.50 | 300 - 195.50 = 104.50 | 445.00 | 445 + 104.50 = 549.50 |
| total | 685.00 | 635.50 | 49.50 | | 549.50 |

Check: 500 + 49.50 = 549.50. February spent more than it took in, and the
balance shows it even though February's revenue was positive.

Seven expense rows are rejected and listed: `2024-02-30` (E102, no such
day), a blank category (E101), `£12.00` (E104), `0` and `-5.00` (E110), a
second identical March rent row (E108) and rent dated 2 April (E111, after
the period).

**In the workbook**, the Expenses sheet holds the accepted rows with their
month. Monthly columns AB to AF are formulas: cash in `=H` (net revenue),
cash out `=SUMIFS(Expenses amount, Expenses month, this month)`, net cash
flow `=cash in - cash out`, the first opening balance `=Dashboard!B31` (the
stated balance, so changing that one cell updates every balance), each later
opening balance `=` the closing balance one row up, and closing balance
`=opening + net cash flow`. The Dashboard shows the stated opening balance,
total cash in, cash out, net cash flow and the closing balance at the end of
the period (the last Monthly row).

### Margin and cash together: the made-up illustration shop

The UCI data has neither cost nor expenses, so margin and cash out are
`not available` on it. `tests/fixtures/synthetic_illustration_shop.xlsx` is
a **made-up** shop (an "About this file" sheet says so) in the .xlsx
template: a Sales sheet with a unit cost on every product line and an
Expenses sheet in the same file, so no `--expenses` is needed. Nothing is
learned from it about any real business; it only lets you follow margin and
cash through one example.

    kpi-workbook build tests/fixtures/synthetic_illustration_shop.xlsx --period-start 2024-01-01 --period-end 2024-04-30 --opening-balance 400 -o out/illustration.xlsx

Products (price / cost per unit): mug 8 / 3, candle 12 / 5, print 20 / 9.

| month | product lines | product revenue | cost of goods | gross margin |
|---|---|---|---|---|
| 2024-01 | 5 mugs 40, 3 candles 36, 2 prints 40 | 116.00 | 15 + 15 + 18 = 48.00 | 68.00 |
| 2024-02 | 4 prints 80, 1 print returned -20, 10 mugs 80 | 140.00 | 36 - 9 + 30 = 57.00 | 83.00 |
| 2024-03 | 6 mugs 48, 2 candles 24, 3 prints 60 | 132.00 | 18 + 10 + 27 = 55.00 | 77.00 |
| 2024-04 | 5 candles 60, 4 mugs 32 | 92.00 | 25 + 12 = 37.00 | 55.00 |
| total | | 480.00 | 197.00 | 283.00 |

Margin % = 283 / 480 = 59.0%. Two orders also pay 4.50 postage, so net
revenue is 480 + 9 = 489.00; postage has no cost in the data and stays out of
margin. The returned print comes back at its cost of 9, as if it went back
on the shelf.

Cash, with an opening balance of 400:

| month | cash in | cash out | net cash flow | closing balance |
|---|---|---|---|---|
| 2024-01 | 120.50 | rent 100 + stock 150 = 250.00 | -129.50 | 400 - 129.50 = 270.50 |
| 2024-02 | 140.00 | rent 100 + card fees 4.20 = 104.20 | 35.80 | 270.50 + 35.80 = 306.30 |
| 2024-03 | 132.00 | rent 100 + stock 90 = 190.00 | -58.00 | 306.30 - 58 = 248.30 |
| 2024-04 | 96.50 | rent 100 + wages 60 = 160.00 | -63.50 | 248.30 - 63.50 = 184.80 |

Check: 400 + 489.00 - 704.20 = 184.80. What it shows: the shop
made a gross margin of 58% to 60% every month and still had less
cash at the end than at the start, because opening stock (150) and rent
are paid whatever is sold. Margin and cash answer different questions.

## 10. Computed twice: SQL and spreadsheet formulas

The tool calculates each KPI in SQL (an in-memory SQLite database) and also
writes the workbook so that Excel or Google Sheets calculates it again with
ordinary formulas:

- **Clean Data**: one row per accepted line, with its `line_type`. `amount`
  is `=quantity*unit_price`. `order_count` is 1 on the first sold product line
  of each order in a month, else 0, so adding it up counts orders. When the
  file has costs, `cost_amount` is `=IF(ISNUMBER(unit_cost),quantity*unit_cost,"")`
  and `amount_with_cost` is `=IF(ISNUMBER(unit_cost),amount,"")`; the empty
  text on lines without a cost is skipped by SUMIFS. Then six customer
  columns: `customer_month` is 1 on the first sold product line of each
  customer in a month (like `order_count`); `first_month` and `last_month` are
  the customer's first and last month with a sale; `repeat_customer` is
  `=IF(AND(customer_month=1,first_month<month),1,0)`; `repeat_overall` is
  `=IF(AND(customer_month=1,first_month=month,last_month>first_month),1,0)`,
  1 once per customer who came back later; and `amount_no_customer` is
  `=IF(ISBLANK(customer_id),amount,0)`. Months are `YYYY-MM` text, so
  comparing them as text puts them in date order.
- **Monthly**: gross sales is
  `=SUMIFS(amount, month, this month, line_type, "product", quantity, ">0")`,
  returns the same with `"<0"`, product revenue `=gross+returns`, postage
  `=SUMIFS(amount, month, this month, line_type, "postage")` and the same for
  discounts, adjustments, fees and test lines; net revenue `=product revenue +
  postage + discounts + adjustments`, orders `=SUMIFS(order_count, month,
  this month)`, AOV `=IF(orders=0,"n/a",gross/orders)` and growth
  `=IF(OR(status<>"full",previous status<>"full",previous net<=0),"n/a",net/previous net-1)`;
  year-over-year growth is the same formula against the row 12 months up. Revenue with unit cost is
  `=SUMIFS(amount_with_cost, month, this month, line_type, "product")`, cost
  of goods the same over `cost_amount`, gross margin `=revenue with cost -
  cost of goods`, margin % `=IF(revenue with cost<=0,"n/a",margin/revenue with
  cost)` and coverage `=IF(gross=0,"n/a",SUMIFS(amount_with_cost, month, this
  month, line_type, "product", quantity, ">0")/gross)`. Customers is
  `=SUMIFS(customer_month, month, this month)`, repeat customers the same over
  `repeat_customer`, rate `=IF(customers=0,"n/a",repeat/customers)` (the first
  month holds the text `n/a`), net revenue without customer ID adds
  `SUMIFS(amount_no_customer, month, this month, line_type, t)` for the four
  revenue types t, and its share is `=IF(net<=0,"n/a",without ID/net)`.
  Days in month is `=DAY(last day of the month)`, days covered
  `=MIN(month end, period end) - MAX(month start, period start) + 1` with the
  period start and end read from two Dashboard cells, and the status
  `=IF(days covered<days in month,"partial","full")`.
- **Line Types**: lines `=COUNTIF(line_type, this type)` and amount
  `=SUMIFS(amount, line_type, this type)`.
- **Monthly, cash**: see section 9.
- **Dashboard**: totals add up the Monthly sheet. The latest full month, its
  month-over-month and its year-over-year growth are read from the last
  Monthly row whose status is `full`. Overall customers =
  monthly customers - monthly repeat customers, added up: each customer is
  new in exactly one month. Overall repeat customers = the sum of
  `repeat_overall`.

Because they are live formulas, a reader can click any KPI cell and follow it
back to the lines it came from.

**Do the two agree?** `kpi-workbook reconcile` checks it. A file saved by the
tool holds formulas but no results, so the check first opens it in LibreOffice
without a window, recalculates everything and saves a calculated copy. Then it
reads each KPI cell and compares it with the SQL number:

- Monthly: 31 cells per month (gross sales, returns, product revenue,
  postage, discounts, adjustments, net revenue, orders, AOV, growth, fees,
  test lines, revenue with unit cost, cost of goods, gross margin, margin %,
  cost coverage, customers, repeat customers, repeat rate, net revenue
  without customer ID, its share, year-over-year growth, days in month, days
  covered, status, cash in, cash out, net cash flow, opening and closing
  balance). The example has 6 months, so 186 cells.
- Dashboard: 29 cells: the same KPIs for the whole period, the latest
  full month with its two growth figures, and the five cash cells.
- Line Types: lines and amount for each of the 6 types, 12 cells.
  In total 186 + 29 + 12 = 227 cells.
- Two numbers match when they differ by at most 0.005, half a penny. Adding
  thousands of amounts with decimals can leave tiny rounding differences such
  as 0.000000000003; those are not real disagreements. A difference of one
  penny is.
- Text must be equal: a month SQL calls `partial` must read `partial`.
- `n/a` matches only `n/a`. If SQL says April's AOV is undefined (no orders)
  and the workbook shows 0, that is a mismatch: the formula would be hiding
  a missing value. Without cost data the margin cells must say
  `not available: no cost data`; a bare `n/a` or a 0 there is a mismatch.
  In the same way a cash cell that cannot be calculated must give its own
  reason (no expense data, no opening balance, or both).
- Every cell of every sheet is also checked for spreadsheet errors: `#REF!`
  (a formula points at a cell that does not exist), `#DIV/0!` (division by
  zero) and `#VALUE!` (arithmetic on text).

Before the cash view was added, the comparison covered 26 cells per month and
24 on the Dashboard. Measured then with LibreOffice: in the example,
January's gross sales cell calculated to 65.50 and SQL said 65.50; AOV
65.50 / 3 = 21.83 in both; May's growth `n/a` in both; January's gross
margin 24.50 in both; the overall repeat rate 50% in both. All 192 cells
matched with no error cells; on the line-type example all 88, on the partly
costed example all 114, on the repeat-customer example all 140, on the
partial-month example all 426, and on the UCI extract all 686, the 130
margin cells among them each reading `not available: no cost data`.

With the cash cells the same files give 227, 103, 134, 165 and 506 cells,
the UCI extract 816 (25 months x 31 + 29 + 12), and the cash example 134
(3 x 31 + 29 + 12). The tests assert that every one of them matches after
recalculation; CI runs those tests with LibreOffice installed. On the UCI
extract the 104 cash cells other than cash in (4 per month and 4 on the
Dashboard) each give the reason. If any cell
differs, the command lists it and ends with exit code 4, so CI fails.

## 11. Safety of text cells

A cell that starts with `=`, `+`, `-` or `@` would normally be read by Excel as
a formula. A sales file could contain such text in a product description. The
tool always writes text from the input as plain text, so it is shown exactly
as typed and never runs.

**The CSV export.** `build --export-csv DIR` also writes three CSV files:
`clean_data.csv` (the accepted lines), `rejected_rows.csv` (the same rows as
the Rejected Rows sheet) and `summary.csv` (rows read, accepted and rejected,
the data period and every KPI total, one per line as section, metric,
value). A CSV file is plain text: it cannot say "this cell is text". So
when someone opens it in a spreadsheet, a description such as
`=HYPERLINK("http://x","click")` becomes a live link, and `-2+3` becomes the
number 1. This is called CSV (or formula) injection: a sales file typed by
anyone could plant a formula that runs on the analyst's computer.

The rule: a text field that starts with `=`, `+`, `-`, `@`, a tab or a
carriage return gets an apostrophe in front. Worked example, one line per
field:

| text in the sales file | written in the CSV | why |
|---|---|---|
| `=1+1` | `'=1+1` | starts with = |
| `-2+3` | `'-2+3` | starts with - |
| `+44 20 7946 0000` (a phone number) | `'+44 20 7946 0000` | starts with + |
| `'quoted` | `''quoted` | starts with an apostrophe, so reading back can always drop exactly one |
| `A=B` | `A=B` | only the first character matters |
| quantity `-1` (a return) | `-1` | a number, not text: never escaped |

To read the file back as data, drop one leading apostrophe from every field
(`read_export` in `export.py` does this). The tests check that this gives the
original values back exactly: clean_data.csv run through the tool's own
checks gives the same accepted lines. On the real UCI extract no text field
needed escaping; on the made-up cash files one did, an expense refund typed
as `-5.00`, which is written `'-5.00` in rejected_rows.csv.

In summary.csv a KPI that cannot be measured holds its reason, for example
`gross_margin,not available: no cost data`, never 0. Numbers are written in
full (`0.15213675213675212` for a 15.2% repeat rate), so a program reading the
file gets the exact SQL value and can round it itself.

## 12. Unusual months: three flag rules

**Why it matters.** An owner wants to know which months need a closer look.
The obvious rule, "flag any month more than 25% up or down on the month
before", fires every November and every January in a seasonal business:
those swings happen every year and are not news. The tool therefore has three
rules, each stated in one sentence, so their results can be compared (the
comparison on 35 years of US Census retail data is section 13). They are in `flags.py` and look at monthly net revenue.

| rule | a month is unusual when | needs |
|---|---|---|
| month over month | net revenue is at least 25% above or below the month before | 1 earlier month |
| year over year | net revenue is at least 25% above or below the same month a year earlier | 12 earlier months |
| median / MAD | its year-over-year change is far from the usual year-over-year change (robust score above 3.5 or below -3.5) | 12 months, then 6 earlier year-over-year changes |

Every rule gives one of five answers for each month: `unusual`, `normal`,
`not enough history` (the earlier months it needs are not in the file),
`not comparable` (the month it compares with is partial, or had zero or
negative revenue, so a % change means nothing) or `partial month` (the month
itself is partial, see section 8, and is not tested).

**Median / MAD in plain words.** Take every earlier year-over-year change.
The median is the middle one. The MAD (median absolute deviation) is the
middle distance of those changes from the median: how far a typical month
strays. The robust score of this month = 0.6745 x (its change - median) /
MAD. The factor 0.6745 makes the score read like a "number of standard
deviations" on well-behaved data; 3.5 is the usual cut-off for this test
(Iglewicz and Hoaglin). Unlike a mean and a standard deviation, the median
and MAD are not pulled about by the one extreme month the test is trying to
find. Only earlier months are used, so a month's flag does not change when
later months arrive.

**Worked example: a seasonal peak** (made up, in the tests). 2022: 100 every
month, December 200. 2023: 10% more in every month, 110 and December 220.

| month | month over month | rule 1 | year over year | rule 2 |
|---|---|---|---|---|
| 2022-12 | 200 / 100 - 1 = +100% | unusual | no 2021 | not enough history |
| 2023-01 | 110 / 200 - 1 = -45% | unusual | 110 / 100 - 1 = +10% | normal |
| 2023-12 | 220 / 110 - 1 = +100% | unusual | 220 / 200 - 1 = +10% | normal |

The month-over-month rule flags the December peak and the January that
follows it, every year. The year-over-year rule sees the same +10% in every
month of 2023 and flags nothing, which is the right answer: the shop grew
10% and kept its usual pattern.

**Worked example: median / MAD** (made up, in the tests). 2022: 100 every
month. 2023, January to June: 104, 108, 106, 110, 102, 108, so the
year-over-year changes are +4, +8, +6, +10, +2 and +8%. July: 120 (+20%).

- January to June have fewer than 6 earlier changes: `not enough history`.
- July: the six earlier changes in order are 2, 4, 6, 8, 8, 10%. Median =
  (6 + 8) / 2 = 7%. Distances from 7: 5, 3, 1, 1, 1, 3; in order 1, 1, 1, 3,
  3, 5, so MAD = (1 + 3) / 2 = 2 points. Score = 0.6745 x (20 - 7) / 2 =
  4.38, above 3.5: **unusual**. The fixed year-over-year rule says normal,
  because +20% is under 25%. For this steady shop, +20% is far out of line.
- August at 107 (+7%): the history now also holds +20%, the median is 8%,
  MAD 2 points, score 0.6745 x (7 - 8) / 2 = -0.34: normal.

**A MAD of zero.** If every earlier change is exactly +10%, all distances are
0 and MAD = 0. Dividing by 0 would make any difference, even +11%, an
infinite score. So the tool never divides by less than 0.01 (1 percentage
point). With the history all +10%: +11% scores 0.6745 x 1 / 1 = 0.67
(normal), +16% scores 0.6745 x 6 / 1 = 4.05 (unusual).

**Too little history.** On an 18-month file only 6 months have a
year-over-year change, and the last of them has 5 earlier ones, so the
median / MAD rule answers `not enough history` for every month. The
year-over-year rule still works from month 13, and the month-over-month rule
from month 2.

**On the UCI extract** (`python -m kpi_workbook.flags
data/sample/online_retail_ii_sample.csv --mapping uci`), 25 months:
month over month flags 17 of the 23 months it can test, year over year 9 of
12, and median / MAD 2 of 6 (June 2011, change +344.0% against a median of
-40.8%, score +10.02; October 2011, +256.3% against -23.9%, score +5.11).
December 2011 is partial and is not tested by any rule. The extract keeps 1
invoice in 50, so its months swing far more than the shop did; these counts
show the rules running on real rows, not which rule is best. That is the job
of the Census comparison in section 13.

**In the workbook.** The Flags sheet has one row per unusual month and rule,
with everything needed to redo the check by hand: the month and its net
revenue, the month it was compared with and its net revenue, the change, the
limit, the numbers in words and the rule as a sentence. For the median / MAD
rule it also gives the median, the MAD and the score. Below the list, a small
table counts how many months each rule called unusual, normal, not enough
history, not comparable or partial. On Monthly, column AG (`flags`) counts
how many rules list that month on the Flags sheet (`COUNTIF`), and the month,
its net revenue and the count are shaded amber when the count is above 0.

Worked example (made up, `tests/fixtures/synthetic_flags.csv`): the median /
MAD example above as one sale a month. Rules 1 and 2 flag nothing (no month
moves 25%), so the Flags sheet has a single row:

| month | rule | net revenue | compared with | its revenue | change | median | MAD | score | limit |
|---|---|---|---|---|---|---|---|---|---|
| 2023-07 | mad | 120.00 | 2022-07 | 100.00 | +20.0% | +7.0% | 0.0200 | 4.38 | 3.5 |

On Monthly, July 2023 (row 20) has 1 in column AG and is shaded; every other
month has 0. The counts table reads: month over month 19 normal, 1 not enough
history; year over year 8 normal, 12 not enough history; median / MAD 1
unusual, 1 normal (August), 18 not enough history.

The flags are written as values when the workbook is built, from the same
SQL net revenue that `reconcile` checks against Monthly column H. If a sales
line is edited inside the workbook, the KPI formulas update but the flags do
not: rebuild the workbook.

**What the rules do not know.** A flag says "look at this month", not "this
month is wrong". The limits (25%, 25%, 3.5, 6 months, 0.01) are stated
defaults, not tuned to any shop. Year-over-year rules compare the same
calendar month, so Easter moving between March and April, or a month with
one more weekend, can still look unusual.

## 13. Which flag rule to trust: a test on 35 years of US retail sales

**Why it matters.** Three rules give three different lists of unusual
months. Picking one because it sounds clever is not good enough: the choice
should come from seeing how each behaves on real sales over many years.
`kpi-workbook evaluate-rules` runs all three, with their default limits, on
the 14 Census Monthly Retail Trade series in `data/sample/census_mrts_nsa.csv`
(total US retail and 13 kinds of business, 1992-01 to 2026-09, not
seasonally adjusted) and measures three things for each rule.

| measure | how it is worked out | what a good rule shows |
|---|---|---|
| flags per 100 months | flagged months / months the rule could test x 100 | few: each flag costs the owner time |
| share on recurring seasonal months | a calendar month is recurring when the rule flags it in more than half of the years it tested it (at least 3 years); share = flags on such months / all flags | near 0%: a flag every December is the season, not news |
| March and April 2020 caught | is the month flagged, in how many of the 14 series | many: the COVID-19 closures were a real shock |

**Worked example** (made up, in `tests/test_rule_eval.py`). 2021-01 to
2024-12: 100 every month, each December 150, and 2024-03 a shock at 50.

- Month over month tests 47 months (the first has no month before). It
  flags the 4 Decembers (+50%), the 3 Januaries after them (100 / 150 - 1 =
  -33.3%), the shock (-50%) and the April after it (+100%): 9 flags,
  9 / 47 x 100 = 19.1 per 100 months. December is flagged in 4 of 4 years
  and January in 3 of 3, so both are recurring and 7 of the 9 flags
  (77.8%) are seasonal. Both shock months are caught.
- Year over year tests 36 months (from 2022-01). Every December is 150
  against 150, so only 2024-03 (50 / 100 - 1 = -50%) is flagged: 1 flag,
  2.8 per 100, none seasonal. April 2024 is 100 against 100: not caught.
- Median / MAD tests 30 months (from 2022-07, after 6 changes). All earlier
  changes are 0, so median 0 and MAD 0, floored at 0.01; 2024-03 scores
  0.6745 x (-0.50 - 0) / 0.01 = -33.7: flagged. 1 flag, 3.3 per 100.

**The result on the Census series** (full tables in
[RULE_EVALUATION.md](RULE_EVALUATION.md)):

| rule | flags per 100 months | flags on recurring seasonal months | March 2020 caught | April 2020 caught |
|---|---|---|---|---|
| month over month, 25% | 6.7 | 263 of 390 (67.4%) | 2 of 14 series | 5 of 14 |
| year over year, 25% | 2.0 | 0 of 116 | 4 of 14 | 9 of 14 |
| median / MAD, 3.5 | 4.1 | 0 of 230 | 8 of 14 | 12 of 14 |

How to explain it in one breath: month over month is mostly the calendar
(two flags in three are a January or December that is flagged nearly every
year) and it misses the 2020 shock in most series. Year over year removes
the season and flags least, but a fixed 25% is too wide for a big, steady
total (US retail was 19.01% below the year before in April 2020 and is not
flagged) and too narrow for a jumpy one (gasoline stations: 11.4 flags per
100 months). Median / MAD also removes the season and measures each series
against its own usual year-over-year change, so it caught the 2020 shock in
the most series; 189 of its 230 flags fall in 2008-2009 (the recession) and
2020-2021. On this evidence median / MAD is the better default on long
files, with year over year as the plain check beside it. The workbook still
shows all three rules.

**What this test does not show.** It uses national totals, which are far
smoother than one shop's sales; 2020 is the only shock tested by name; and
median / MAD needs 18 months of history, so a shop with a shorter file gets
only the month-over-month rule.

## 14. The two charts on the Dashboard

An owner reads a trend faster from a picture than from a column of numbers.
To the right of the Dashboard KPIs (from cell E4) there are two native Excel
charts. They are not pictures: each one points at cells on the Monthly sheet,
so when a formula there changes, the chart redraws.

- **Net revenue by month** (bar chart). Bars come from Monthly `H2:H<last>`
  (net revenue), labels from `A2:A<last>` (the months). A partial month's bar
  is drawn lighter. On the UCI extract the data ends on 9 December 2011, so
  December 2011 holds 9 days of sales; at full colour it would look like a
  collapse. The colour is set when the file is built, from the same partial
  flag as Monthly column AA.
- **Month-over-month growth** (line chart). Points come from Monthly
  `AH2:AH<last>`, a chart column next to the flags:
  `=IF(ISNUMBER(K2),K2,NA())`. Column K holds the text `n/a` when growth is
  not defined (first month, a partial month on either side, or a month
  before that was zero or negative). A chart draws text as 0, so a plain
  reference to K would show a 0% point, "no change", for a month where
  there is no answer at all. `#N/A` is the spreadsheet value that charts
  leave out. The chart is also set to join the line across a left-out point
  ("span"); without that, LibreOffice draws `#N/A` as 0 as well. Every real
  month has a round marker, so a month without a marker is a month whose
  growth is `n/a`. The line is straight between months, not smoothed: a
  smooth curve dips and peaks between points at values no month had.

Worked example, `tests/fixtures/synthetic_yoy_partial.csv` (made up): 15
months, January 2023 to March 2024, with January 2023 starting on the 16th
and March 2024 ending on the 10th. The bar chart has 15 bars, the first and
the last lighter. On the growth chart January 2023 has no point (nothing
before it), February 2023 has none (the month before is partial), March
2023 is at 50 / 40 - 1 = +25%, April 2023 is at 0% (50 after 50: a real
"no change", so it does get a point), February 2024 is at 50 / 30 - 1 =
+66.7%, and March 2024 has no point (partial). `tests/test_charts.py`
checks these values after LibreOffice recalculates the file, and checks the
chart types, titles and cell ranges.

`reconcile` does not count the chart column as a KPI, but it checks it: in
each month the column must equal the SQL growth within 0.005, or be `#N/A`
where SQL has no growth. `#N/A` anywhere else is still reported as an error
cell.

## 15. The Summary and Definitions sheets

**Why they exist.** The owner wants one page, not eight sheets. The analyst
who sends the file wants the definitions to travel with it, so nobody has
to ask "does net revenue include postage?".

**Summary** is the first sheet, so the file opens on it. It is set to print
on one portrait page (File > Print, or save as PDF). It has three blocks:

- **Headline KPIs**: the data period, the latest full month, net revenue,
  orders, AOV, month-over-month and year-over-year growth of the latest full
  month, gross margin, margin %, cost coverage, the repeat-customer rate with
  the share of net revenue without a customer ID, net cash flow and the
  closing balance.
- **Data quality**: rows read, accepted and rejected (and expense rows
  rejected when there is an Expenses sheet), the cancellation lines without a
  matching sale and their value.
- **Unusual months**: for each flag rule, how many months it calls unusual
  out of the months it could test (unusual + normal), and how many months at
  least one rule flags.

Nothing on the page is typed in. Each KPI and data-quality value is a
reference to the Dashboard cell with the same meaning, such as
`=Dashboard!B5` for net revenue, with the Dashboard's number format. Each
rule count is a reference to the Flags count table, such as `=Flags!B9`;
the text beside it, "of 12 months the rule could test", is the formula
`="of "&(Flags!B9+Flags!C9)&" months the rule could test"`. The last count
is `=COUNTIF(Monthly!AG2:AG<last>,">0")`: months whose flags column is above
0. A value that cannot be measured shows the same `n/a` or
`not available: ...` text as on the Dashboard.

Worked example, `synthetic_yoy_partial.csv` (section 8, made up): net
revenue 20 + 40 + 8 x 50 + 60 + 100 + 30 + 50 + 15 = 715.00; the latest
full month is 2024-02, with +66.7% month over month and +25.0% year over
year; 15 rows read, 15 accepted, 0 rejected. Month over month calls 4 of 12
testable months unusual, year over year 1 of 1, median/MAD 0 of 0 (too
little history); 4 of 15 months are flagged by at least one rule (2023-03,
2023-12, 2024-01, 2024-02). Margin reads `not available: no cost data` and
the closing balance `not available: no expense data or opening balance`.
`tests/test_summary_definitions.py` checks the formulas and, after
LibreOffice recalculates the file, these values.

`reconcile` also reads which cell each Summary value copies (from the built
file) and checks, after recalculation, that the Summary shows the same value
within 0.005. These copies are not counted again as KPI cells; `reconcile`
prints them on their own line, for example "Summary cells equal to the cell
they copy: 23 of 23".

On the committed UCI extract the page shows net revenue 420,442.17, 770
orders, AOV 550.74, latest full month 2011-11 with -33.8% month over month
and -6.7% year over year, repeat-customer rate 15.2% with 10.0% of net
revenue without a customer ID, 18,969 rows read, 18,323 accepted, 646
rejected, 317 cancellation lines without a matching sale (-6,642.62), and
17 of 23, 9 of 12 and 2 of 6 testable months unusual under the three rules,
19 of 25 months flagged by at least one.

**Definitions** is the last sheet: one row per term, 82 in all. Every KPI
on the Dashboard, the data period, the cash terms, the three flag rules and
their five results, the data-quality counts and cancellation statuses, every
validation code and every line type. Each row gives:

| column | holds |
|---|---|
| term | the name; for a Dashboard KPI, exactly its Dashboard label |
| group | KPI, data period, cash, unusual months, data quality, validation code or line type |
| where in this workbook | the Dashboard cell and the Monthly column, e.g. `Dashboard B5; Monthly H (net_revenue)` |
| definition | the formula in words, e.g. "Gross sales / orders. Postage is not part of the order value." |
| not available when | when the cell shows `n/a` or `not available` instead of a number, and why |
| docs/HOW_IT_WORKS.md section | the section of this page with the worked example |

The rows come from one list in `definitions.py`. The flag rules use the same
sentence that the Flags sheet writes beside a flagged month, the line types
the reason on the Line Types sheet, and the validation codes the reason and
fix shown on Rejected Rows, so the definitions cannot drift from what the
code does. The tests check that every Dashboard label and every Monthly
column has a definition row and that every section number exists here.

## 16. Version numbers and the 1.0.0 release

A version number is a label for one exact state of the code, so a reader can
say "the figures in this README came from kpi-workbook 1.0.0" and someone else
can install that same state. The label is written in two places,
`pyproject.toml` (what the installer reads) and `kpi_workbook/__init__.py`
(what `kpi-workbook --version` prints), and CHANGELOG.md has a heading for it.

A *wheel* is the ready-to-install file of a Python package
(`kpi_workbook-1.0.0-py3-none-any.whl`). `pip install` on it gives the
`kpi-workbook` command without the rest of the repository.

The release is made by `.github/workflows/release.yml` when a tag such as
`v1.0.0` is pushed. Worked through for 1.0.0:

1. `scripts/release_notes.py v1.0.0 --check` drops the `v`, then compares
   `1.0.0` with pyproject.toml (`1.0.0`) and `__init__.py` (`1.0.0`). Had
   either said `0.2.0`, it would print `__init__.py says 0.2.0, the tag says
   1.0.0` and stop the release (exit 1). It then copies the text under
   `## [1.0.0] - 2026-12-04` in CHANGELOG.md, up to the `## [0.2.0]` heading,
   as the release text.
2. The wheel is built and installed into a new, empty environment, so it is
   tested the way a user would get it, not from the source folder.
   `kpi-workbook --version` there must print exactly `kpi-workbook 1.0.0`.
3. That installed copy builds a sample workbook from the committed UCI
   extract (`kpi-workbook-1.0.0-uci-sample.xlsx`), and the wheel, the source
   archive and the workbook are attached to the GitHub release.

The CI `wheel` job repeats step 2 and the build on every push and pull
request, so a packaging fault shows up before a tag is made.

One thing the wheel does not carry is the data folder. `kpi-workbook
evaluate-rules` therefore needs the Census CSV path when run from an
installed wheel; without it, it says which file is missing and exits 2.

## 17. What the tool does not do yet

The workbook has not been opened in Excel or Google Sheets by the tests; only
LibreOffice recalculates and pictures it. The README sections 'Limitations'
and 'Next steps' list what is still missing, and no result for it is claimed.
