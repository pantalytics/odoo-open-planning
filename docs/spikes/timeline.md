# Spike: can OCA `web_timeline` carry the timeline?

26 December 2026. Question: is a thin layer on `web_timeline` 19.0 (OCA/web, 19.0.1.0.1, on vis-timeline)
enough for the timeline in [DESIGN.md](../DESIGN.md), or do we write a view of our own?

**Answer: our own view.** It is two times too slow for decision 9 on a desktop and unusable on a phone at that size,
it has no keyboard at all, and a row without shifts does not exist in it.

## What ran

Odoo 19.0 Community in the official image, PostgreSQL 16, Chromium from Playwright at 1440 x 900, and at 390 x 844 with
touch. One small module with a model `spike.shift` (name, resource, start, stop, hours) and
`<timeline date_start date_stop default_group_by="resource_id" mode="month">`. 100 resources, 5,000 shifts of four hours
in this month. "Open" is from starting the action to the first shift painted plus two animation frames, assets in the browser's
cache, third time and later. Other work ran on the same 4 CPUs, so read the numbers as an order of size.

## What came out

| Need | Measured or seen | Enough |
|---|---|---|
| Month, 100 rows, 5,000 shifts, desktop, within 2 s | 4.1, 3.9, 3.7 s. Of it 2.4 s and 0.9 s are two blocks in which the browser does nothing else | no |
| The same on a phone screen | 13.3, 11.7, 10.9 s, one block of 10 to 12 s | no |
| Drag a shift | Follows the pointer: 20 moves in 0.67 s. After the drop one write, then all 5,000 are read and drawn again: blocked for 2.6 s and 0.5 s | no |
| Resize | Handles on a selected shift | yes |
| Make by dragging | Ctrl and drag; a plain drag moves the timeline | half |
| Rows for people without a shift | Rows come from the shifts found: somebody free has no row, and free people are what a planner looks for | no |
| Capacity per row, working hours shaded | None. A row's label is one HTML string; weekends are grey for all alike | no |
| Reads only what is on screen | No: the whole domain is read, whatever period is shown | no |
| Short shifts in a month | True to scale: four hours is 7 pixels, with the text beside it. A person with 50 shifts takes 6 lines (desktop), 21 (phone) | no |
| Keyboard | No element in it takes the focus; 40 times Tab does not reach a shift | no |
| Screen reader | No roles, no labels | no |
| Touch | Pan and zoom from vis-timeline; no difference between scrolling and dragging a selected shift | half |
| Odoo 19 look | Its own buttons and colours. No previous and next, no period in the title | no |
| Its tests | QUnit, in a bundle Odoo 19 no longer runs; Hoot tests would be new work | no |
| Weight | 1.6 MB of JavaScript (vis-timeline), loaded when it opens | half |
| Licence | AGPL-3. Rental, Field Service, Projects and Manufacturing would depend on it, and those are LGPL-3 | no |

What is missing is in vis-timeline's model (position is always time to scale, one flat list of items, HTML strings), not in
the OCA's layer over it. A thin layer would have to replace rows, drawing, loading, keyboard and dragging, so it would not be thin.

## What we take from it

No code. Two ideas from its documentation: the group column writes back on a drop, and a click on empty space makes a record
with the row and time filled in.

## Decided

`pan_web_gantt`, view type `pan_gantt`: OWL, no library. Only the rows on screen are drawn, only the period on screen is read,
and in week and month a shift fills its half day or day, so it can be read. The same measurement on it is at the end of
[pan_web_gantt/README.md](../../pan_web_gantt/README.md).
