# Open Planning: design

Written by Rutger's AI agent (Pantalytics), not reviewed by a human.

## Goal

A small company on Odoo 19 Community (5 to 100 people and machines) plans who works when: shifts in a week, people on
projects, machines on jobs. The planner sees it on one timeline, people see their own on a phone. It also takes over the
shifts of an Odoo that comes from Enterprise.

**Done:**
1. A planner makes next week for ten people in five minutes: drag, resize, copy last week, repeat, open shifts,
   and sees double bookings, time off and hours against the contract. Then publishes, and people get one mail.
2. An employee sees their own published shifts on a phone, takes an open one, and asks to swap where the company allows it.
3. Shifts keep their local time over the clock change, and work over time zones, nights and weekends.
4. Migrate puts an Enterprise backup's shifts, roles, templates, repeats, materials and sending history here.

## Parts

| Module | What | Licence |
|---|---|---|
| `pan_web_gantt` | A Gantt view for any model: rows by group, day to year, drag, resize, make by dragging, progress and capacity, keyboard and touch. A building block for Planning, Rental, Field Service, Projects and Manufacturing. Own code, unless the spike shows OCA `web_timeline` carries it (docs/spikes/timeline.md) | LGPL-3 |
| `pan_planning` | Shifts, roles, templates, repeats, publishing, own schedule, reports. Depends on `hr`, `resource`, `mail` | LGPL-3 |
| `pan_planning_holidays`, `pan_planning_project`, `pan_planning_sale` | Install themselves: time off on the timeline; planned hours on a task and against timesheets; hours sold on an order | LGPL-3 |

## Decisions

1. Own model names (`pan.planning.shift`, `.role`, `.template`, `.repeat`), so nothing clashes with another planning app.
2. **Draft and published.** People see published shifts only, their own and those the company opens to all. A change after publishing
   marks the shift until it is sent again. Copy and repeat give drafts.
3. **A person or a material** (`resource.resource`), or nobody: an open shift. Allocated hours and percentage follow the working calendar.
4. **Conflicts** (double booked, time off, outside working hours, more than the contract) are shown, never blocked, and can be filtered.
5. **Repeats** are worked out in the resource's time zone, made ahead by a job in batches, and never twice. Changing one asks: this, or this and later.
6. **Links** to a schedule for somebody without a login are off by default, end by themselves and can be withdrawn.
7. **Rights:** user sees own and published, planner plans their company, manager sets up. Nobody files anything in another's name; a note for the
   planner is not readable by others. Proven over RPC, not only on the screen.
8. Copy week, publish and repeat are safe against a double click and two tabs.
9. Large: 100 rows and 5,000 shifts in a month open within two seconds.

## Rules

Our fields on others' models carry `pan_`. Odoo Enterprise's code is never opened, copied or quoted, and neither is
the code of other vendors' apps for the same job: work from this page, the public user documentation, Community's code and
the OCA's (with its licence and credit). Public repository: no customer names. English, no em-dashes. A Python file stays under
500 lines. Standard Odoo words and widgets, no explaining sentences on the screen.
