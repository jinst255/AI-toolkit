"""The check of an answer's statements against the pages they are about (tools/browser/grounds.py)."""
import sys

from env import KIT, done, ok

sys.path.insert(0, str(KIT / "tools/browser"))
import grounds as G  # noqa: E402

A, B, LIST = "https://jobs.test/1", "https://jobs.test/2", "https://jobs.test/list"
TEXTS = {A: """Intern - Sales Operations. Apply artificial intelligence to sales compensation data and turn it into clear insights.
Minimum qualifications
Currently pursuing a bachelor's or master's degree in business, economics, finance, supply chain, or marketing. Graduating no sooner than September 2027.
Preferred: advanced proficiency in Excel and PowerPoint""",
         LIST: "Intern - Sales Operations, Boise, Idaho\nIntern - Test Engineer, Manassas, Virginia, posted 2 days ago\nWarehouse helper"}
TRUE = f"""## 1. Intern - Sales Operations
**Link:** {A}
**What it is:** using artificial intelligence on sales compensation data to turn it into insights for the business.
- Pursuing a bachelor's or master's degree in business, economics, finance, supply chain or marketing, graduating in September 2027 or later
- Advanced Excel and PowerPoint preferred
- Your fit: you bring Python and a desktop application, but computer science students are not named, so this one is a stretch
"""
MADE_UP = f"""## 1. Intern - Sales Operations
**Link:** {A}
- Pursuing a degree in Computer Science, Information Systems, Statistics or a related technical field with strong programming experience
- Build dashboards and data pipelines with Python, Tableau and SQL for forecasting and pipeline visibility
"""
ok("what the page says passes, also in other words", G.unfounded(TRUE, TEXTS) == {})
f = G.unfounded(MADE_UP, TEXTS)
ok("likely but invented requirements are caught", list(f) == [A] and len(f[A]) == 2)
ok("the page's own words are handed over", "economics, finance" in G.excerpt(TEXTS[A], f[A], 300))
f = G.unfounded(MADE_UP.replace(A, B), TEXTS)
ok("a page that was never opened is caught too", list(f) == [B])
ok("what a list says about a page that was not opened passes",
   G.unfounded(f"## 2\n{B}\n- Intern - Test Engineer in Manassas, Virginia, posted 2 days ago\n- Warehouse helper", TEXTS) == {})
ok("what was done, and closing notes, are no claims", G.unfounded(
    f"## Steps\n1. Opened {A} and attached the finished document to the upload field below the second heading\n"
    f"2. Downloaded the earlier document and stored everything inside the personal folder on this computer\n"
    f"## Notes\n- {A} renders its bullets strangely, some sentences break off halfway through because of scripts", TEXTS) == {})
ok("each line of a list by its own address", list(G.unfounded("\n".join(
    [f"- [Job {i}](https://jobs.test/x{i}): warehouse helper" for i in range(5)] +
    [f"- [Sales]({A}): requires Python, Tableau, statistics coursework, pipelines, forecasting experience, engineering background"]), TEXTS)) == [A])
SHOP = "https://shop.test/travel"
SHELF = {SHOP: "Travel\n11 results\nIt's Only the Himalayas £45.17\nThe Road to Little ... £23.21\nUnder the Tuscan Sun £37.33"}
ROW = "| The Road to Little Dribbling: Adventures of an American in Britain (Notes From a Small Island #2) | £23.21 | One |"
SHOWN = f"The five cheapest travel books on the bookshop's website sorted by price are:\n\n| Title | Price | Stars |\n|---|---|---|\n{ROW}\n\nSource: {SHOP}"
ok("a title the page cuts short, and the line above a table, are no made-up claims", G.unfounded(SHOWN, SHELF) == {})
ok("another long title still is", G.unfounded(SHOWN.replace("The Road to Little Dribbling:", "Walking Endless Mountain Trails with Seven Stubborn Donkeys,"), SHELF) != {})
done()
