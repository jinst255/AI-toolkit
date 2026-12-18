---
name: data-notebook
description: Analyse a table (CSV, Excel) and hand over the result as a notebook, charts or a PDF. Cleaning data, totals by group or month, charts, a report to hand in. Use for homework with data, sales, spending or measurements.
---

# From a table to a result that can be handed in

1. **Look** at the file: columns, number of rows, the first lines. Do not guess a unit or currency that is not written: say "amount".
2. **Check all six, and print the count of each**: empty cells · rows that are there twice (`df.duplicated().sum()`) · the same word spelled two
   ways (`value_counts()` of every text column) · negative or impossible numbers · dates that do not parse or lie outside the period ·
   numbers stored as text. Say for each what you found and what you did with it. A row you are not sure about (a repeat may be a real second
   sale, a minus may be a refund): choose, and say how the totals differ the other way.
3. **Write the notebook** with write_file to NAME.ipynb as plain text, `# %% [markdown]` before each text cell and `# %%` before each code
   cell (never as JSON): a short text cell before each step, code that anybody can run, `plt.show()` after each chart. Text
   cells hold no numbers and no {braces} (they are not filled in there). A sentence with a number is written by code:
   `from IPython.display import Markdown, display` and `display(Markdown(f"**{month}** brought in the most: {total:,.2f}."))`.
4. **Charts**: plot against the real labels (`ax.bar(names, values)`), never `set_xticks(range(n))` over an index that starts at 1: the labels
   move by one. Months and dates stay in calendar order, other names from big to small. Title, axis names, one thing per chart. A sentence about
   the course of the year must fit the numbers.
5. **Run it in place** (nothing to set up, the home folder can be written): `jupyter nbconvert --to notebook --execute --inplace NAME.ipynb` (pip install jupyter pandas matplotlib first if
   they are missing). There must be no error and no warning left in the output.
6. **Compare each chart with its table**: look_at(NAME.ipynb, "which name has the highest point, and are the labels readable?"). It must be the
   name the table says. Then make the PDF: make_document(NAME.ipynb, pdf).
7. Leave only the notebook, the PDF and the data. Delete helper files.
