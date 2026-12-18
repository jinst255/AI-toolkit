---
name: web-jobs
description: Jobs on real websites. Finding and comparing listings (jobs, internships, housing, products, plans), collecting a long list into a table, filling in a form or application, copying answers between pages, working behind the user's login. Use when the result depends on what a site shows now.
---

# Jobs on websites

First decide which tool each part needs:
- **research** finds things out (which sites, typical prices, facts about a company). It reads pages, it cannot click.
- **browse_web** works on a site: filters, forms, listings, tables, downloads, anything after a click.

## Finding and comparing listings
1. Write the user's limits as a checklist (price incl. fees, place, dates, must-haves). If a limit that decides everything is
   missing (budget, city), ask once; otherwise choose and say so.
2. One browse_web per site: name the site, the filters to set, and what to bring back for each hit (price, place, date, condition,
   **page address**). Many hits: "save them to the table NAME with the columns …".
3. Look closer at the best ones: browse_web with `items` = their page addresses (one page each, never several in one task) and the
   questions still open. Under a minute each, and nothing gets mixed up.
4. Drop what fails a limit and say why. Never fill a gap with a guess: write "not stated".
5. check_links on every address you will give. Replace the dead ones.
6. Show: the 3 to 5 best with the reason and the trade-off, then the table file. Say which sites could not be read.

## A long list into a table
Say the columns, the table's name and where the list goes on ("all pages"). When the answer says it stopped at the step limit, call
browse_web again: "go on from page N, same table name", then put the files together. Compare the number of rows with the number the
site states.

## Forms and applications
Put every detail for the form in the task, and the files to attach in `files`. Take them from the user or their documents, never
from your head. Free-text answers: write them yourself first, in the user's words and from their real experience, and show them.
Submit is always the user's: the page stays open for them. List what is filled in and what is empty.

## Matching a resume to jobs
Read the resume with read_file. First the list (titles, places, addresses), choose 4 to 6, then `items` for what each asks. For each job take the stated requirements from the page itself, then two columns: has it (the line of the
resume that shows it) and gap. Do not stretch: a course is not a job.
A posting you could not open has no requirements: never write what such jobs "typically" ask. Take another posting that opens, or
write "not read". A table the browser saved holds what it read: read_file it before writing.
Also bring back, when stated: pay, closing date, year of study wanted, visa sponsorship. Read the resume again just before writing: courses count.
Compare the graduation date and degree with what the posting asks before anything else: they decide most internships.
A cover letter says only what the resume or the user says. No duties, results or feelings that nobody mentioned; ask, or leave them out.

## Copying the user's own answers to a new page
Give both addresses. Questions and options are matched by their words. What the old page marks wrong stays blank and is named.

## Behind a login
signed_in: true, one job at a time. If it says there is no sign-in for the site, tell the user: Browse for me → Sign-ins → Sign in to a
site. Never ask for a password.
