# One file, start to finish: a worked example to check by hand

**This shop is made up. No finding comes from it.** The file exists so that a
reader can follow 12 rows through every step of the tool and check each
number with a calculator. [HOW_IT_WORKS.md](HOW_IT_WORKS.md) explains each
step on its own, with a different small file per step; this page follows one
file through all of them, so you can see how a rejected row in step 1
changes a result in step 3.

The file is `tests/fixtures/synthetic_worked_example.csv`. The test
`tests/test_worked_example.py` asserts every figure below, and fails if this
page's input table or build output no longer match the file and the code.

## The input

A shop sells mugs (8.00 each, cost 3.00) and greeting cards (1.50 each, cost
0.50) in February and March 2024. Row numbers count the header as row 1, as a
spreadsheet does. Every row has `description` and `country` filled in too;
they do not affect any number and are left out here.

| row | order_id | order_date | customer_id | product_id | quantity | unit_price | unit_cost |
|---|---|---|---|---|---|---|---|
| 2 | A1 | 2024-02-03 10:00 | K1 | MUG | 3 | 8.00 | 3.00 |
| 3 | A1 | 2024-02-03 10:00 | K1 | POST | 1 | 4.50 | |
| 4 | A2 | 2024-02-10 12:00 | K2 | CARD | 10 | 1.50 | 0.50 |
| 5 | A2 | 2024-02-10 12:00 | K2 | CARD | 10 | 1.50 | 0.50 |
| 6 | A3 | 2024-02-17 09:30 | | MUG | 2 | 8.00 | 3.00 |
| 7 | CA2 | 2024-02-20 15:00 | K2 | CARD | -4 | 1.50 | 0.50 |
| 8 | A4 | 2024-03-02 11:00 | K1 | CARD | 5 | 1.50 | 0.50 |
| 9 | A4 | 2024-03-02 11:00 | K1 | MUG | 1 | 8.00 | 3.00 |
| 10 | A5 | 2024-03-09 14:00 | K3 | MUG | 2 | 0.00 | 3.00 |
| 11 | A6 | 2024-03-16 10:30 | K3 | CARD | 6 | 1.50 | 0.50 |
| 12 | CA7 | 2024-03-23 16:00 | K3 | MUG | -1 | 8.00 | 3.00 |
| 13 | A8 | 2024-03-28 09:00 | | BANK CHARGES | 1 | 2.00 | |

The command, with the period stated because the shop traded for the whole
of both months (the first sale is on 3 February and the last line on 28
March, see step 7):

    kpi-workbook build tests/fixtures/synthetic_worked_example.csv --period-start 2024-02-01 --period-end 2024-03-31 -o out/worked_example.xlsx

It prints:

```
rows read: 12  accepted: 10  rejected: 2
  rejected E106: 1
  rejected E108: 1
  warning  W201: 2
synthetic_worked_example.csv row 5, column order_id: E108 duplicate line (value: 'same as row 4'). Fix: This line is identical in every column to an earlier line; delete the copy, or add a distinguishing field if it was a real second sale or payment.
synthetic_worked_example.csv row 10, column unit_price: E106 unit price is zero (value: '0.00'). Fix: Zero-price lines are not sales (often stock write-offs): leave them out, or enter the real price.
expenses: none given (an Expenses sheet or --expenses), so cash out and the balance are not available
months: 2  net revenue: 70.00  orders: 5  AOV: 15.90
  product revenue: 65.50  postage: 4.50  discounts: 0.00  adjustments: 0.00
  not in revenue: fees 2.00  test lines 0.00
  gross margin: 42.00  margin %: 64.1%  cost of goods: 23.50  revenue with unit cost: 65.50  cost coverage: 100.0%
  customers: 3  repeat customers: 1  repeat rate: 33.3%  net revenue without customer ID: 16.00 (22.9%)
  period: 2024-02-01 to 2024-03-31 (stated)  partial months: none
  latest full month: 2024-03 (net revenue 16.50)  month-over-month growth: -69.2%  year-over-year growth: n/a
  cash: opening balance not available: no opening balance  cash in 70.00  cash out not available: no expense data  net cash flow not available: no expense data  closing balance not available: no expense data or opening balance
  product    lines:      8  amount:        65.50
  postage    lines:      1  amount:         4.50
  discount   lines:      0  amount:         0.00
  adjustment lines:      0  amount:         0.00
  fee        lines:      1  amount:         2.00
  test       lines:      0  amount:         0.00
cancellation lines checked: 2  matched: 1  partly matched: 0  unmatched: 1  no customer ID: 0
  value without a matching sale: -8.00  value not checked (no customer ID): 0.00
wrote out/worked_example.xlsx
```

The steps below get each of those numbers by hand.

## Step 1. Check every row

Two rows fail and go to the Rejected Rows sheet; the other ten are accepted.

- Row 5 is identical to row 4 in every column, so it is a copy (E108). If
  it were kept, order A2 would count 20 cards instead of 10.
- Row 10 has a unit price of 0.00 (E106). A sale at zero is usually a stock
  write-off or a free sample, not revenue.

Rows read = accepted + rejected: 12 = 10 + 2. If that did not add up, the
tool would stop instead of writing a workbook.

Rows 6 and 13 have no customer ID. That is a warning (W201), not an error:
the lines stay in revenue, but they cannot be counted for any customer
(step 6).

## Step 2. What kind of line is each row?

The type comes only from product_id:

- `POST` (row 3) is postage: it counts in net revenue, in its own column.
- `BANK CHARGES` (row 13) is a fee the shop pays its bank. It is a cost,
  not a sale, so it is kept out of revenue (2.00 on the Line Types sheet).
- Every other code is a product: rows 2, 4, 6, 7, 8, 9, 11 and 12, which is
  the "product lines: 8" above.

## Step 3. Cancellations: is there a sale to undo?

A line with a negative quantity is a cancellation or return. Each one is
matched against earlier sales of the same product to the same customer.

- CA2 (row 7): K2 hands back 4 cards. K2 bought 10 cards on order A2
  (row 4) earlier, so all 4 are covered: matched.
- CA7 (row 12): K3 hands back 1 mug. K3's only mug purchase was row 10,
  and row 10 was rejected in step 1 for its zero price. With no accepted
  sale behind it, the cancellation is unmatched, worth -1 x 8.00 = -8.00.

This is why one file is worth following end to end: a row rejected in step
1 is the reason a line shows on the Unmatched Cancellations sheet in step 3.
The tool does not guess which is wrong (the zero price, or the return); it
lists both for a person to check. The unmatched value is a check only: the
-8.00 still lowers March revenue.

## Step 4. Revenue, orders and average order value

Line amount = quantity x unit price.

| | February | March |
|---|---|---|
| product sales lines | A1 3 x 8.00 = 24.00; A2 10 x 1.50 = 15.00; A3 2 x 8.00 = 16.00 | A4 5 x 1.50 = 7.50; A4 1 x 8.00 = 8.00; A6 6 x 1.50 = 9.00 |
| gross sales | 24.00 + 15.00 + 16.00 = **55.00** | 7.50 + 8.00 + 9.00 = **24.50** |
| returns and cancellations | CA2 -4 x 1.50 = **-6.00** | CA7 -1 x 8.00 = **-8.00** |
| product revenue | 55.00 - 6.00 = **49.00** | 24.50 - 8.00 = **16.50** |
| postage | **4.50** (A1) | **0.00** |
| net revenue | 49.00 + 4.50 = **53.50** | **16.50** |
| fees, not in revenue | 0.00 | **2.00** (A8) |
| orders (an order with at least one product sold) | A1, A2, A3 = **3** | A4, A6 = **2** |
| average order value = gross sales / orders | 55.00 / 3 = **18.33** | 24.50 / 2 = **12.25** |

Both months together: net revenue 53.50 + 16.50 = **70.00**, product
revenue 49.00 + 16.50 = **65.50**, 3 + 2 = **5** orders, AOV (55.00 +
24.50) / 5 = 79.50 / 5 = **15.90**.

Three things a hand-built sheet often gets wrong, and how they come out
here:

- CA2 and CA7 are not orders. They lower revenue but do not add to the
  order count, so they do not drag AOV down a second time.
- The bank charge on A8 is not a sale. A8 sells no product, so it is not an
  order either.
- AOV divides gross sales, not net revenue: it describes the basket when
  the order was placed. Postage is not part of the basket.

## Step 5. Gross margin

Cost of goods = quantity x unit cost, on product lines. A cancellation takes
its cost back out, as if the goods went back into stock.

| | February | March |
|---|---|---|
| cost of goods | A1 3 x 3.00 = 9.00; A2 10 x 0.50 = 5.00; A3 2 x 3.00 = 6.00; CA2 -4 x 0.50 = -2.00; total **18.00** | A4 5 x 0.50 = 2.50; A4 1 x 3.00 = 3.00; A6 6 x 0.50 = 3.00; CA7 -1 x 3.00 = -3.00; total **5.50** |
| gross margin = product revenue - cost of goods | 49.00 - 18.00 = **31.00** | 16.50 - 5.50 = **11.00** |
| margin % = gross margin / product revenue | 31.00 / 49.00 = **63.3%** | 11.00 / 16.50 = **66.7%** |

Total: cost of goods 18.00 + 5.50 = **23.50**, gross margin 65.50 - 23.50
= **42.00**, margin % 42.00 / 65.50 = **64.1%**. Every product line has a
unit cost, so cost coverage is **100.0%**. The 4.50 of postage is in net
revenue but not in margin, because its cost is not in the data.

## Step 6. Repeat customers, and revenue nobody can be named for

A customer counts in a month when they bought at least one product there.

- February: K1 (A1) and K2 (A2) = 2 customers. A3 has no customer ID. It is
  the first month of the file, so nobody can have bought earlier: the
  repeat rate is `n/a`, not 0%.
- March: K1 (A4) and K3 (A6) = 2 customers. K1 also bought in February, so
  1 repeat customer: 1 / 2 = **50%**.
- Whole file: K1, K2 and K3 = **3** customers. Only K1 bought in two
  different months, so 1 / 3 = **33.3%**.

Net revenue without a customer ID: A3's 16.00 (row 13 also has no customer,
but a fee is not revenue). 16.00 / 70.00 = **22.9%** of net revenue cannot
be tied to any customer, so the 33.3% describes the other 77.1% only. In
February alone it is 16.00 / 53.50 = 29.9%.

## Step 7. Growth, partial months and the unusual-month flag

Month-over-month growth = this month's net revenue / last month's - 1. For
March: 16.50 / 53.50 - 1 = -0.692, so **-69.2%**. February has no month
before it in the file, so its growth is `n/a`. Year-over-year growth needs
the same month a year earlier, which a two-month file does not have: `n/a`.

Why the command states the period: without `--period-start` and
`--period-end` the tool takes the period from the first to the last line,
3 February to 28 March. Then February covers 27 of 29 days and March 28 of
31, both are marked `partial`, and growth between them is `n/a`, because a
part month compared with another part month can mislead. The same `build`
command without the two options prints

    period: 2024-02-03 to 2024-03-28 (first to last order date)  partial months: 2024-02 (27 of 29 days, net revenue 53.50), 2024-03 (28 of 31 days, net revenue 16.50)
    latest full month: none, so no growth is shown

The flag rules (`python -m kpi_workbook.flags tests/fixtures/synthetic_worked_example.csv --period-start 2024-02-01 --period-end 2024-03-31`):

- Rule 1, month over month: March moved 69.2%, which is at least 25%, so
  March is **unusual**. February has no month before it: `not enough
  history`. The Flags sheet has one row, `16.50 against 53.50 in 2024-02:
  -69.2%, limit 25%`, and March is highlighted on the Monthly sheet.
- Rules 2 and 3 compare with a year earlier: `not enough history` for both
  months.

A flag means "look at this month". Here the reason is visible in the rows:
March has fewer, smaller orders and a returned mug.

## Step 8. Where each number sits in the workbook

The workbook does not paste these numbers; it calculates them with formulas
that a reader can click on. In `out/worked_example.xlsx`:

- Clean Data has the 10 accepted lines. Column L is the amount (`=I2*J2`,
  quantity x unit price), column H the line type, column D the month.
- Monthly row 2 is February and row 3 is March. Gross sales B2 is
  `SUMIFS` of Clean Data amounts for that month, line type `product` and a
  quantity above 0. Net revenue is `H2 = D2+E2+F2+G2` (product revenue +
  postage + discounts + adjustments). AOV is `J2 = IF(I2=0,"n/a",B2/I2)`.
  March's growth is `K3 = IF(OR(AA3<>"full",AA2<>"full",H2<=0),"n/a",H3/H2-1)`.
- Dashboard B5, net revenue, is `=SUM(Monthly!H2:H3)`, which gives 70.00.
- Rejected Rows lists rows 5 and 10 with their code and fix; Unmatched
  Cancellations lists CA7; Line Types shows the 2.00 fee kept out of
  revenue; Flags shows March.

`kpi-workbook reconcile` recalculates these formulas in LibreOffice and
compares each cell with the SQL figure. It needs LibreOffice installed, and
it was not run on this file for this page.

## What this example does not show

- Cash: there is no Expenses sheet and no opening balance, so cash in is
  70.00 (net revenue) and the rest reads `not available` with the reason.
  The cash view is worked by hand in section 9 of
  [HOW_IT_WORKS.md](HOW_IT_WORKS.md).
- Year-over-year growth and the median/MAD rule need at least 13 months;
  see sections 8 and 12 of HOW_IT_WORKS.md.
- Discounts and manual adjustments: see section 3 of HOW_IT_WORKS.md.
