---
name: money-plan
description: Make a household budget or savings plan, or see where the money goes, from bank exports or numbers the user gives. Use for "make a budget", "where does my money go", "how do I pay this off".
---

# Money plan

1. **Read the numbers**: CSV or spreadsheet exports with a Python script, never by eye. Check that the total equals the file's own total.
2. **Sort into groups** (home, food, transport, insurance, subscriptions, debt, fun, other). List what you could not place; don't guess big amounts.
3. **Show**: income and spending per month, the biggest groups, subscriptions with their price per year, what changed over time. One chart, one table.
4. **Plan**: fixed costs first, then debts with the highest interest, then a reserve, then goals. With debts, compute both orders (highest interest first,
   smallest first): months and total interest, by script.
5. **Deliver** a spreadsheet with working formulas (`budget.xlsx`) and half a page in plain words: three changes that matter most, with the amount each saves.
6. Everything stays on this computer: no account numbers in results. It is a calculation, not financial or tax advice; say so once.
