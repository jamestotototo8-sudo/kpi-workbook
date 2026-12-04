# How it works

This page explains, without code, what the tool does to a sales sheet and how
each number in the workbook is calculated. The examples use two small
made-up files, invented for testing, so each figure can be checked with a
calculator: `tests/fixtures/synthetic_kpi_lines.csv` (18 product lines) and
`tests/fixtures/synthetic_line_types.csv` (18 lines of every line type). The
tests assert exactly these figures.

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

## 4. The KPIs, with a worked example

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

## 5. Computed twice: SQL and spreadsheet formulas

The tool calculates each KPI in SQL (an in-memory SQLite database) and also
writes the workbook so that Excel or Google Sheets calculates it again with
ordinary formulas:

- **Clean Data**: one row per accepted line, with its `line_type`. `amount`
  is `=quantity*unit_price`. `order_count` is 1 on the first sold product line
  of each order in a month, else 0, so adding it up counts orders.
- **Monthly**: gross sales is
  `=SUMIFS(amount, month, this month, line_type, "product", quantity, ">0")`,
  returns the same with `"<0"`, product revenue `=gross+returns`, postage
  `=SUMIFS(amount, month, this month, line_type, "postage")` and the same for
  discounts, adjustments, fees and test lines; net revenue `=product revenue +
  postage + discounts + adjustments`, orders `=SUMIFS(order_count, month,
  this month)`, AOV `=IF(orders=0,"n/a",gross/orders)` and growth
  `=IF(previous net<=0,"n/a",net/previous net-1)`.
- **Line Types**: lines `=COUNTIF(line_type, this type)` and amount
  `=SUMIFS(amount, line_type, this type)`.
- **Dashboard**: totals add up the Monthly sheet.

Because they are live formulas, a reader can click any KPI cell and follow it
back to the lines it came from.

**Do the two agree?** `kpi-workbook reconcile` checks it. A file saved by the
tool holds formulas but no results, so the check first opens it in LibreOffice
without a window, recalculates everything and saves a calculated copy. Then it
reads each KPI cell and compares it with the SQL number:

- Monthly: 12 cells per month (gross sales, returns, product revenue,
  postage, discounts, adjustments, net revenue, orders, AOV, growth, fees,
  test lines). The example has 6 months, so 72 cells.
- Dashboard: the same 12 KPIs for the whole period (growth: the latest month).
- Line Types: lines and amount for each of the 6 types, 12 cells.
  In total 72 + 12 + 12 = 96 cells.
- Two numbers match when they differ by at most 0.005, half a penny. Adding
  thousands of amounts with decimals can leave tiny rounding differences such
  as 0.000000000003; those are not real disagreements. A difference of one
  penny is.
- `n/a` matches only `n/a`. If SQL says April's AOV is undefined (no orders)
  and the workbook shows 0, that is a mismatch: the formula would be hiding
  a missing value.
- Every cell of every sheet is also checked for spreadsheet errors: `#REF!`
  (a formula points at a cell that does not exist), `#DIV/0!` (division by
  zero) and `#VALUE!` (arithmetic on text).

In the example, January's gross sales cell calculates to 65.50 and SQL says
65.50; AOV 65.50 / 3 = 21.83 in both; May's growth is `n/a` in both. All 96
cells match and no error cells are found. On the line-type example all 48
cells match (2 months x 12 + 12 + 12), so each line landed in the same column
in SQL and in the workbook. On the UCI extract all 324 cells match
(25 months x 12 + 12 + 12). If any cell differs, the command lists it and ends
with exit code 4, so CI fails.

## 6. Safety of text cells

A cell that starts with `=`, `+`, `-` or `@` would normally be read by Excel as
a formula. A sales file could contain such text in a product description. The
tool always writes text from the input as plain text, so it is shown exactly
as typed and never runs.

## 7. What the tool does not do yet

Gross margin, repeat-customer rate, the cash view, charts, unusual-month flags
and the test of the flag rules on Census data are planned in
`docs/ROADMAP.md`. They are not in this version, and no result for them is
claimed.
