# Evaluating the unusual-month rules on the Census retail series

The workbook can flag a month by three rules (see section 12 of
[HOW_IT_WORKS.md](HOW_IT_WORKS.md)): month over month (25%), year over year
(25%) and a median/MAD score on the year-over-year change (3.5). Which one
should a small business owner rely on? This page runs all three, with their
default limits and no tuning, on 35 years of real US retail sales and
reports what came out.

## Data

The committed extract `data/sample/census_mrts_nsa.csv` of the US Census
Bureau Monthly Retail Trade Survey (public domain, details in
[DATA.md](DATA.md)): sales not seasonally adjusted, millions of US dollars,
for total retail and food services and 13 kinds of business, 1992-01 to
2026-09, 417 months per series, 14 series. The last month, 2026-09, is a
preliminary Census estimate; it is used as published. These are national
totals, much smoother than one shop's sales.

## What is measured

Produced by:

    kpi-workbook evaluate-rules

(`python -m kpi_workbook.rule_eval` is the same; the code is
`src/kpi_workbook/rule_eval.py`, the hand-worked tests
`tests/test_rule_eval.py`.) For each rule and series:

- **Flags per 100 months tested.** Flagged months / months the rule could
  test x 100. A month without the history the rule needs (the first month
  for month over month, the first 12 for year over year, the first 18 for
  median/MAD) is not counted.
- **On recurring seasonal months.** A calendar month (say December) is
  recurring for a rule on a series when the rule flags it in more than half
  of the years it tested it, and in at least 3 years. A flag that comes back
  nearly every year marks the season, not news. The share is the flags on
  such calendar months out of all flags.
- **March and April 2020 caught.** Whether the first two months of the
  COVID-19 closures in the United States are flagged. Not every kind of
  business fell: building and garden stores (444) sold 6.96% more in March
  2020 and 4.82% more in April than a year before, so a rule that leaves them
  alone there is right, not wrong.

Numbers over all 14 series are pooled: flags added up, months tested added
up.

## Result

14 series, 1992-01 to 2026-09; shock months: 2020-03, 2020-04

| rule | months tested | flags | flags per 100 months | on recurring seasonal months | 2020-03 caught | 2020-04 caught |
|---|---|---|---|---|---|---|
| month over month, 25% | 5,824 | 390 | 6.7 | 263 (67.4%) | 2 of 14 | 5 of 14 |
| year over year, 25% | 5,670 | 116 | 2.0 | 0 (0.0%) | 4 of 14 | 9 of 14 |
| median/MAD on YoY change, 3.5 | 5,586 | 230 | 4.1 | 0 (0.0%) | 8 of 14 | 12 of 14 |

Flags by year, all series together (years without a flag left out):

- month over month, 25%: 1992 6, 1993 12, 1994 16, 1995 15, 1996 14, 1997 11, 1998 11, 1999 12, 2000 11, 2001 12, 2002 12, 2003 13, 2004 10, 2005 11, 2006 10, 2007 11, 2008 12, 2009 11, 2010 14, 2011 14, 2012 10, 2013 9, 2014 12, 2015 10, 2016 11, 2017 9, 2018 9, 2019 8, 2020 25, 2021 16, 2022 9, 2023 5, 2024 6, 2025 7, 2026 6
- year over year, 25%: 2000 3, 2001 1, 2004 2, 2005 2, 2006 1, 2007 1, 2008 6, 2009 10, 2010 3, 2011 1, 2020 25, 2021 50, 2022 9, 2026 2
- median/MAD on YoY change, 3.5: 1993 1, 1994 7, 1995 3, 1997 1, 1998 1, 1999 1, 2000 7, 2001 7, 2004 2, 2005 1, 2008 23, 2009 48, 2018 1, 2020 55, 2021 63, 2022 7, 2023 1, 2024 1

### Reading it

1. **Month over month mostly flags the calendar.** 263 of its 390 flags
   (67.4%) fall on a calendar month it flags in most years: January and
   December for electronics (443), clothing (448), sporting goods and books
   (451) and general merchandise (452), March for building and garden (444).
   General merchandise has 52 flags, all on January or December. And it
   misses the shock: total retail fell 0.46% from February to March 2020 and
   14.01% from March to April, below the 25% limit both times, so neither
   month is flagged; over the 14 series it catches March 2020 in 2 and
   April in 5.
2. **Year over year is the quietest and has no seasonal flags**, 2.0 per 100
   months, none on a recurring calendar month. But with a fixed 25% limit it
   is too blunt for a large, steady total: total retail was 7.10% below a
   year earlier in March 2020 and 19.01% below in April, and neither is
   flagged. It catches March 2020 in 4 series and April in 9. On a volatile
   series it is noisy instead: gasoline stations (447), whose sales follow
   the oil price, get 11.4 flags per 100 months, including every month from
   2022-01 to 2022-08. 75 of its 116 flags (65%) fall in 2020 and 2021; 2021
   alone has 50, the recovery measured against the closed months of 2020.
3. **Median/MAD catches the shock best and has no seasonal flags.** It
   catches March 2020 in 8 series and April 2020 in 12, the two misses in
   April being building and garden (444, +4.82% on a year earlier) and
   general merchandise (452, -2.95%), where nothing unusual happened that
   month. It flags more often than year over year, 4.1 per 100 months, but
   189 of its 230 flags (82%) fall in 2008-2009 (71, the recession) and
   2020-2021 (118). Its limit scales with each series' own history: total
   retail's year-over-year change in April 2020 was -19.01% against a median
   of +4.75% and a MAD of 0.0181 over the earlier changes, a score of
   0.6745 x (-0.1901 - 0.0475) / 0.0181 = -8.86, far past -3.5; on gasoline
   the same rule gives 4.8 flags per 100 months instead of 11.4.

### What this means for the default

On this evidence, month over month should not be the rule an owner relies
on: two flags in three are the season. Of the two seasonal rules, median/MAD
caught the 2020 shock in more series (8 and 12 of 14 against 4 and 9) and
flagged the 2008-2009 recession; year over year is quieter but misses
shocks in large, steady series and fires all the time on volatile ones. So
median/MAD is the better default on long series, with year over year as the
plain-language check beside it.

The workbook still writes all three rules to the Flags sheet, as before; this
evaluation does not change what `build` does. Median/MAD needs 18 months of
history (12 for the first year-over-year change, 6 earlier changes), so on a
shorter file only month over month can say anything.

### Limits of this test

- 2020 is the only shock tested by name. Nothing here says how the rules
  treat a smaller, local shock such as a road closure outside one shop.
- "Recurring" is a rule of thumb: more than half of at least 3 tested years.
  A shop with a strong December would see the same pattern; a shop whose
  peak moves (Easter in March or April) would not show as recurring under
  this measure, and both month-over-month and year-over-year flags can come
  from that move.
- The national series are large and smooth. One shop's monthly sales swing
  far more (the UCI extract's year-over-year changes run from -71.0% to
  +344.0%), and every rule flags more there. The limits are the stated
  defaults; none was tuned on this data.
- The median/MAD history grows from 1993 on and includes 2008-2009 and
  2020-2021 once they have happened, which makes the rule slightly more
  tolerant after a shock.

## Every series

month over month, 25%, by series:

| series | flags per 100 months | on recurring months | recurring calendar months | 2020-03 | 2020-04 |
|---|---|---|---|---|---|
| total Retail and food services sales, total | 1.4 | 0.0% | none | no | no |
| 441 Motor vehicle and parts dealers | 1.0 | 0.0% | none | no | no |
| 442 Furniture and home furnishings stores | 2.6 | 0.0% | none | no | yes |
| 443 Electronics and appliance stores | 18.0 | 74.7% | Jan, Dec | no | yes |
| 444 Building mat. and garden equip. and supplies dealers | 5.0 | 90.5% | Mar | no | no |
| 445 Food and beverage stores | 0.2 | 0.0% | none | yes | no |
| 446 Health and personal care stores | 1.2 | 0.0% | none | no | no |
| 447 Gasoline stations | 1.0 | 0.0% | none | no | no |
| 448 Clothing and clothing access. stores | 18.0 | 90.7% | Jan, Dec | yes | yes |
| 451 Sporting goods, hobby, musical instrument, and book stores | 20.0 | 81.9% | Jan, Dec | no | yes |
| 452 General merchandise stores | 12.5 | 100.0% | Jan, Dec | no | no |
| 453 Miscellaneous store retailers | 7.0 | 0.0% | none | no | no |
| 454 Nonstore retailers | 5.0 | 0.0% | none | no | no |
| 722 Food services and drinking places | 0.7 | 0.0% | none | no | yes |

year over year, 25%, by series:

| series | flags per 100 months | on recurring months | recurring calendar months | 2020-03 | 2020-04 |
|---|---|---|---|---|---|
| total Retail and food services sales, total | 0.7 | 0.0% | none | no | no |
| 441 Motor vehicle and parts dealers | 2.5 | 0.0% | none | yes | yes |
| 442 Furniture and home furnishings stores | 1.2 | 0.0% | none | no | yes |
| 443 Electronics and appliance stores | 1.5 | 0.0% | none | no | yes |
| 444 Building mat. and garden equip. and supplies dealers | 0.5 | 0.0% | none | no | no |
| 445 Food and beverage stores | 0.2 | 0.0% | none | yes | no |
| 446 Health and personal care stores | 0.0 | n/a | none | no | no |
| 447 Gasoline stations | 11.4 | 0.0% | none | no | yes |
| 448 Clothing and clothing access. stores | 2.5 | 0.0% | none | yes | yes |
| 451 Sporting goods, hobby, musical instrument, and book stores | 1.0 | 0.0% | none | no | yes |
| 452 General merchandise stores | 0.0 | n/a | none | no | no |
| 453 Miscellaneous store retailers | 1.2 | 0.0% | none | no | yes |
| 454 Nonstore retailers | 3.0 | 0.0% | none | no | yes |
| 722 Food services and drinking places | 3.0 | 0.0% | none | yes | yes |

median/MAD on YoY change, 3.5, by series:

| series | flags per 100 months | on recurring months | recurring calendar months | 2020-03 | 2020-04 |
|---|---|---|---|---|---|
| total Retail and food services sales, total | 6.3 | 0.0% | none | yes | yes |
| 441 Motor vehicle and parts dealers | 4.0 | 0.0% | none | yes | yes |
| 442 Furniture and home furnishings stores | 8.3 | 0.0% | none | yes | yes |
| 443 Electronics and appliance stores | 2.5 | 0.0% | none | yes | yes |
| 444 Building mat. and garden equip. and supplies dealers | 3.8 | 0.0% | none | no | no |
| 445 Food and beverage stores | 1.0 | 0.0% | none | yes | yes |
| 446 Health and personal care stores | 0.8 | 0.0% | none | no | yes |
| 447 Gasoline stations | 4.8 | 0.0% | none | no | yes |
| 448 Clothing and clothing access. stores | 7.3 | 0.0% | none | yes | yes |
| 451 Sporting goods, hobby, musical instrument, and book stores | 2.8 | 0.0% | none | yes | yes |
| 452 General merchandise stores | 2.3 | 0.0% | none | no | no |
| 453 Miscellaneous store retailers | 2.5 | 0.0% | none | no | yes |
| 454 Nonstore retailers | 3.8 | 0.0% | none | no | yes |
| 722 Food services and drinking places | 7.8 | 0.0% | none | yes | yes |
