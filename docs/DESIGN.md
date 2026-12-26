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
| `pan_web_gantt` | A Gantt view for any model: rows by group, day to year, drag, resize, make by dragging, progress and capacity, keyboard and touch. A building block for Planning, Rental, Field Service, Projects and Manufacturing. Own code: OCA `web_timeline` opened a month in 4 seconds, on a phone in 11 to 13 ([spike](spikes/timeline.md)) | LGPL-3 |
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

## Choices the decisions left open

The simplest that a small company expects. Changing one is a change to this list.

| About | Choice |
|---|---|
| A week | Monday to Sunday by the person's clock, for hours against the contract and the hours report. The timeline shows the week the user's language has, and Copy Previous Week copies what is seven days before it |
| Outside working hours | Told on the shift and has its own filter, but does not count as a conflict: an evening is often on purpose |
| Searching conflicts | In the period on the timeline; elsewhere from a month ago on |
| Time off | The reason is never shown, only Time Off. A closing day shows its name. Only planners see either |
| Copy week | Leaves out repeats that make that week themselves. Somebody who left becomes an open shift |
| Copy and Publish | Follow the filter of the timeline |
| Repeats | Changing every shift of a repeat is This and later on its first one. Made 6 months ahead (1 to 24, per company). The 31st is the last day of a shorter month. One changed or deleted by itself stays so when later ones are changed |
| Employees can | Nothing, ask to swap, or give back, until some days before (2). A swap stays theirs until a colleague takes it |
| Taking an open shift | At once, without a planner's yes, when the role fits and the person is free. No role on either side fits everything |
| Cancelled | Who had a published shift that moved to somebody else or was deleted is told at the next Publish. What is over is no news |
| Mail | In the queue, one per person, deleted once sent. The list Sent keeps who got how many new, changed and cancelled |
| Somebody who leaves | Archiving keeps past shifts, coming ones become open drafts, links stop |
| Settings | Need Odoo's own Settings right, as in every app |
| Not there | Planning by itself, a chatter on a shift, changes of a colleague live on the screen, a calendar feed, printing |

## For the modules that connect

What `pan_planning_holidays`, `_project` and `_sale` need is here, so they override and copy nothing:

| Hook | For |
|---|---|
| `resource.resource._pan_get_leaves(start, stop)` | Everything that keeps somebody away, `{id: [(start, stop, reason)]}`; conflicts, capacity and grey days follow. Add requests that wait for approval here |
| `resource.resource._pan_get_leave_reason(leave)` | What a planner reads of one |
| `pan.planning.shift._get_copied_fields()` | Fields a copy, a repeat and a duplicate take along, such as a task or an order line |
| `pan.planning.shift._pan_gantt_row_info(...)` | A note, an image or other capacity on a row, such as hours sold; `_pan_gantt_rows` for rows of its own |
| `pan.planning.shift._write_shifts(values)` | Writing without the question about repeats |
| `pan.planning.sending._mail(resource, email, items, open_shifts)` | The mail of one person |

## Where the tables of an Enterprise database go

For Migrate. A repeat is made from its shifts, as Enterprise keeps no first time; `_get_occurrence` works out the rest.

| Table | Column | Place, or why not |
|---|---|---|
| `planning_slot` | `id` | The external id of the `pan.planning.shift` |
| | `resource_id`, `company_id`, `role_id`, `template_id`, `state`, `allocated_hours`, `allocated_percentage` | The field with that name |
| | `employee_id`, `department_id`, `user_id`, `manager_id` | Follow from `resource_id` |
| | `start_datetime`, `end_datetime` | `start`, `stop` |
| | `name` | `note` |
| | `slot_properties` | `properties` |
| | `request_to_switch` | `swap_requested` |
| | `publication_warning` | `to_resend`. For a published shift also fill `sent_resource_id`, `sent_start` and `sent_stop`, or the next Publish calls it new |
| | `recurrency_id` | `repeat_id`, with `repeat_index` counted from the first shift |
| | `was_copied` | None: `copied_from_id` needs to know from which, and it only stops a second copy |
| | `previous_template_id`, `template_reset` | None: they undo a choice on the form while it is open |
| | `access_token` | None: old links stop. A new one is a `pan.planning.link` |
| | `sale_line_id`, `sale_order_id` | `pan_planning_sale`; until that is there Migrate keeps them aside |
| `planning_role` | `id`, `name`, `color`, `sequence`, `active` | `pan.planning.role`, the field with that name |
| | `slot_properties_definition` | `shift_properties_definition` |
| `planning_slot_template` | `id`, `sequence`, `active`, `role_id`, `start_time`, `end_time`, `duration_days` | `pan.planning.template`, the field with that name |
| `planning_recurrency` | `id`, `company_id`, `repeat_interval`, `repeat_unit`, `repeat_until`, `repeat_number` | `pan.planning.repeat`, the field with that name |
| | `repeat_type` | `repeat_type`, `x_times` becomes `number` |
| | `last_generated_end_datetime` | None: `next_start` and `last_index` follow from the shifts there are |
| `planning_planning` | `id`, `company_id` | `pan.planning.sending`; who got it is not in this table, so `line_ids` stays empty |
| | `start_datetime`, `end_datetime` | `first_day`, `last_day`, by the clock of the company |
| | `include_unassigned` | `include_open` |
| | `access_token` | None, as above |

## Rules

Our fields on others' models carry `pan_`. Odoo Enterprise's code is never opened, copied or quoted, and neither is
the code of other vendors' apps for the same job: work from this page, the public user documentation, Community's code and
the OCA's (with its licence and credit). Public repository: no customer names. English, no em-dashes. A Python file stays under
500 lines. Standard Odoo words and widgets, no explaining sentences on the screen.
