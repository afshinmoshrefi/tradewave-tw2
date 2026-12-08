---
title: "Timing Check: Sell Now or Wait?"
slug: "timing-check-sell-now-or-wait"
summary: "Already planning to buy or sell? Timing Check shows, week by week, how often waiting a few weeks beat acting today in past years, with the median year and the worst year. Learn how to run it, how to read it, and what a Steady week means."
date: "2026-12-08"
author: "TradeWave Research"
reading_minutes: 4
order: 7
tags: ['timing-check', 'wave-viewer', 'platform', 'analysis-tools']
related: ['using-the-wave-viewer', 'median-vs-average-return', 'how-many-years-of-data-seasonal-backtest', 'when-to-exit-a-seasonal-trade']
faq:
  - q: "What does Timing Check do?"
    a: "For a buy or sell you already plan to make within 4, 8, 13 or 26 weeks, it checks every coming week against acting today. For each week it shows in how many past years waiting helped, the median year (half of the years did better, half did worse) and the worst result."
  - q: "What does Steady mean in Timing Check?"
    a: "A week is Steady only when waiting helped in at least 2 of 3 years, it helped in both the older half and the newer half of the years, and the median year also helped."
  - q: "What if no week is Steady?"
    a: "Then timing has not mattered much for that symbol in that period, and you can act on your own schedule. That is a normal and useful answer."
  - q: "Is Timing Check a trading signal?"
    a: "No. It is a research tool for a decision you already made. It shows history only, not a forecast or a recommendation, and it never names one best week."
---

## Key Takeaways

- Timing Check is for a buy or sell you **already plan** to make, for example to raise cash, rebalance, take a gain, or put new money to work.
- It answers one question: **in past years, did waiting a few weeks turn out better than acting today?**
- For each coming week you see how often waiting helped, the median year and the worst year.
- A week is marked **Steady** only when the history is strong and consistent. If no week is Steady, timing has not mattered much.
- It never picks one "best" week, and it is not a forecast.

## Why Timing Check Exists

Many people do not need a new trade. They need to make a trade they already decided on: sell shares for a house payment, trim a position that grew too big, or invest a bonus. The question is simple: do it today, or wait a few weeks?

Timing Check uses TradeWave's own history for that exact symbol and those exact dates to show what waiting did in past years. It does not tell you what to do. It shows you the record so you can decide.

## How to Run a Timing Check

1. Load a symbol in the [Wave Viewer](/learn/using-the-wave-viewer.html).
2. Open the **Analysis** menu in the bar chart toolbar and pick **Timing Check**.
3. Choose **Sell** or **Buy**, and choose **within 4, 8, 13 or 26 weeks**.
4. Optional: type an **amount**, for example 50000, to see results in dollars.
5. Choose the **History**: 10, 15, 20, 25, 30, 40 or 50 years, **All years**, or **Other** to type any number from 8 to 100. Your plan can limit how many years you see.
6. Optional: choose one **PE cycle** year. PE+0 is a US presidential election year, PE+1 the year after, PE+2 the midterm year and PE+3 the year before the next election. The check then uses only that kind of year.
7. Click **Check**.

A PE cycle year keeps only 1 year in 4. The check needs at least 8 completed years to judge, so a PE year needs about 32 years of history. When you pick a PE year, History changes to All years. You can change it back.

You can also ask Tara in the chat: *"I plan to sell HD within 8 weeks. Sell now or wait?"* Tara runs the check, gives a short answer, and opens the full table. Ask *"What about KO?"* to run the same check for another symbol.

## How to Read the Table

Each row is one coming week. The window always starts today.

| Column | What it means |
|---|---|
| Wait until | The date of that week. |
| Waiting helped | In how many past years waiting until that date beat acting today. |
| Median year | Half of the past years did better than this and half did worse (the median), from your side. |
| Worst year | The worst result from your side, and the year it happened. |
| Steady | A check mark when the week passes all three Steady rules. |

**Plus always means waiting helped you.** For a sell, a plus means the price was higher later, so you would have received more. For a buy, a plus means the price was lower later, so you would have paid less.

If you typed an amount, two more columns show the median and worst results in dollars.

## What Steady Means

A week is marked **Steady** only when all three are true:

1. Waiting helped in **at least 2 of 3 years**.
2. It helped in **both the older half and the newer half** of the years. A pattern that worked only long ago, or only recently, is not Steady.
3. The **median year** also helped, so a few big years cannot carry a weak record.

With fewer than 8 completed years, Timing Check says there are too few years to judge.

## When No Week Is Steady

Often the headline says **timing has not mattered much**. That is a real answer, not a failure. It means waiting a few weeks did not reliably help in the past, so you can act on your own schedule without worrying that you are picking a bad week.

## Always Check the Worst Year

Even a Steady week had bad years. The Worst year column shows how much waiting cost in the worst case. Ask yourself whether you could accept that result before you decide to wait. The [MFE and MAE guide](/learn/mfe-and-mae-explained.html) explains why the bad years matter as much as the good ones.

## Good to Know

- Every number comes from TradeWave's engine for the exact window from today to each week.
- Taxes, fees and your own cash needs are not included.
- **Download CSV** saves every week with all the numbers.
- Free accounts use one weekly free belief check per Timing Check. Paid plans that include the market run it as part of the plan.

Timing Check shows history only. It is not a forecast or a recommendation.
