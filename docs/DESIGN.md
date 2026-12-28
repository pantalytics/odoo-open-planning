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
5. Tasks, work orders, manufacturing orders and time off have a timeline too, with the other views of their own app,
   also in an Odoo without Planning.

## Parts

| Module | What | Licence |
|---|---|---|
| `pan_web_gantt` | A Gantt view for any model: rows by group, day to year, drag, resize, make by dragging, progress and capacity, keyboard and touch. A building block for Planning, Rental, Field Service, Projects and Manufacturing. Own code: OCA `web_timeline` opened a month in 4 seconds, on a phone in 11 to 13 ([spike](spikes/timeline.md)) | LGPL-3 |
| `pan_web_gantt_resource` | Working hours, days off and closing days of a person or a machine on the rows of a timeline. What Planning and the timelines below share | LGPL-3 |
| `pan_planning` | Shifts, roles, templates, repeats, publishing, own schedule, reports. Depends on `hr`, `resource`, `mail` | LGPL-3 |
| `pan_planning_holidays`, `pan_planning_project`, `pan_planning_sale`, `pan_planning_attendance` | Install themselves: time off on the timeline; planned hours on a task and against timesheets; hours sold on an order; planned hours against attendances | LGPL-3 |
| `pan_project_timeline` | Projects on a timeline, and tasks with a planned start per person and per project | LGPL-3 |
| `pan_mrp_timeline` | Work orders per work center, manufacturing orders per product | LGPL-3 |
| `pan_holidays_timeline` | Who is away, per department | LGPL-3 |
| `pan_attendance_timeline` | Attendances per employee, against the working hours | LGPL-3 |
| `pan_event_track_timeline` | The tracks of an event, per location. Needs `pan_web_gantt` only: a location has no working hours | LGPL-3 |
| `pan_maintenance_timeline` | Maintenance requests per technician, team and equipment | LGPL-3 |

The last six do not need `pan_planning`. They install themselves when their app and `pan_web_gantt_resource` are there, so
with Planning, and can be installed by hand without it.

## Decisions

1. Own model names (`pan.planning.shift`, `.role`, `.template`, `.repeat`), so nothing clashes with another planning app.
2. **Draft and published.** People see what was sent to them and nothing newer: their own shifts and those the company opens to all.
   Changed, reset to draft or deleted after that, a shift stays on their schedule and link as it was sent until the planner publishes.
   They read `pan.planning.schedule`, never the shift itself. Copy and repeat give drafts.
3. **A person or a material** (`resource.resource`), or nobody: an open shift. Allocated hours and percentage follow the working calendar.
4. **Conflicts** (double booked, time off, outside working hours, more than the contract) are shown, never blocked, and can be filtered.
5. **Repeats** are worked out in the resource's time zone, made ahead by a job in batches, and never twice. Changing one asks: this, or this and later.
6. **Links** to a schedule for somebody without a login are off by default, end by themselves and can be withdrawn. What can be done there is a
   setting of its own, off too. So is the **calendar feed**, an address for a calendar app.
7. **Rights:** user sees own and published, planner plans their company, manager sets up. Nobody files anything in another's name; a note for the
   planner is not readable by others. Proven over RPC, not only on the screen.
8. Copy week, publish and repeat are safe against a double click and two tabs.
9. Large: 100 rows and 5,000 shifts in a month open within two seconds.

## Choices the decisions left open

The simplest that a small company expects. Changing one is a change to this list.

| About | Choice |
|---|---|
| A week | Monday to Sunday by the person's clock, for hours against the contract and the hours report, and on the timeline of Planning whatever the language. Copy Previous Week copies what is seven days before it |
| Outside working hours | Told on the shift and has its own filter, but does not count as a conflict: an evening is often on purpose |
| Searching conflicts | In the period on the timeline; elsewhere from a month ago on |
| Time off | The reason is never shown, only Time Off. A closing day shows its name. Only planners see either |
| Copy week | Leaves out repeats that make that week themselves, and one shift for every one that is there already with the same person, role and times: a week copied in another Odoo has no mark of it. Two open shifts at once stay two. Somebody who left becomes an open shift |
| The filter of the timeline | One on people, materials or a department leaves the open shifts, as they are there to give to them; the rest of the filter counts for them too. Copy, Publish, Print and Auto Plan take what is on the screen (`_get_timeline_domain()`). The shifts of one employee, from Employees, are without open ones. Auto Plan may choose somebody the filter hides |
| Repeats | A person chooses up to 999 times; a longer one that is ended or changed ends on a day. Changing every shift of a repeat is This and later on its first one. Made 6 months ahead (1 to 24, per company). The 31st is the last day of a shorter month. One changed or deleted by itself stays so when later ones are changed |
| Employees can | Nothing, ask to swap, or give back, until some days before (2). A swap stays theirs until a colleague takes it |
| Taking an open shift | At once, without a planner's yes, when the role fits and the person is free. No role on either side fits everything. Taking, giving back and asking to swap say which shift it was, and for a second and a half nothing else can be tapped: the next shift slides under the finger |
| Auto Plan, what | The open shifts that did not start yet: of the period and the filter on the screen, or those selected in the list. A draft stays a draft; a published one waits for Publish, as after any change of a planner. Of a repeat only that one shift changes |
| Auto Plan, who | Who has the role, whose default role it is first, then who has the least of their contract hours planned, that week and then in the weeks around it. Within the working hours and the contract period, not off, not double booked, not over the hours of that week. Two halves of 50% fit, as everywhere here. Per day the shift that the fewest people can do goes first |
| Auto Plan, a shift without a role | Stays open, and says No Role. Everybody may take it, but choosing somebody for it would be a guess, and it could be a machine |
| Auto Plan, flexible hours | Somebody without fixed hours is left out, as in the documentation of Odoo: nothing says when they work. A material without hours is always there |
| Auto Plan, afterwards | Says how many are planned, and how many are left with why. View shows them, Undo makes them open again, except what somebody changed, published or took since |
| Auto Plan, orders | A draft shift per working day from the first day of Plan on, at most 90 days, of one person when somebody can do all of it. The day is around what is there already, and never less than an hour. On the timeline only what has to start in that period: by its delivery date, and without one any week will do. A planner who does not see the orders plans none |
| Cancelled | Who had a published shift that moved to somebody else or was deleted is told at the next Publish, and sees it until then; until that Publish the row of that person says how many. What is over is no news |
| Reset to Draft | Asks first. The shift stays on the schedule as it was sent, and the next Publish of its period sends it again: no mail when it is the same, Changed when it is not |
| Changed | The mail says what it is and what it was. Back to what was sent is no news |
| The planner is told | When somebody takes, gives back or asks to swap, in Odoo or by mail as their preference is: who made the shift or its repeat, else who last published, else every planner. An employee can do none of the three while a change waits to be published |
| Mail | In the queue, one per person, deleted once sent. The list Sent keeps who got how many new, changed and cancelled |
| Somebody who leaves | Archiving keeps past shifts, coming ones become open drafts, links stop; they get no mail. Who takes over a shift of a repeat with This and later gets the whole rest of it |
| Employees and Materials | Two lists in the settings of Planning. A new person is made in Employees, and needs the right for that |
| Reading and acting with a link | Two settings. A link is a secret in a mail, and mails are forwarded: showing a schedule to the wrong person is one thing, giving away a shift another. Acting follows Employees Can, by the same rules and code as My Schedule, only ever by a form that is sent and never by opening an address |
| Who acts with a link | Whoever has it, as the person it is about. Somebody of the company who is logged in as another user sees the page without buttons, so that a planner who tries a link does nothing in the name of an employee |
| The link in the mail of Publish | Who has no login gets theirs when links are on. The one that is open serves again; a new one is made when there is none, or when it ends before the last shift in the mail (or before half the days of a new link, for a shift further ahead). A planner's own end date is never moved |
| Mail about open shifts | To who can take them: who has a login, and with acting by a link everybody with the role |
| Calendar feed | What My Schedule or the link shows, as it was sent, a month back and a year ahead. One address per person and company. It has no last day: a calendar app that is refused goes quiet, and nobody notices a missing shift. It ends when the person renews or withdraws it, when the employee is archived, and when the company turns it off. Made with a login, also with that login, as My Schedule. Made with a link it follows the rule of the link: who may see the page may have the feed, also an employee whose user is archived. It ends when a planner withdraws an open link of that person or links are turned off; not when a link ends by itself, or an ended one is deleted. With more companies active: the first one the person works for that has it on |
| Who sees a feed's address | Only who it is about: planners, managers and the log of Odoo do not |
| An event in the feed | One UID per shift, also once it is deleted and until the next Publish. No SEQUENCE and no LAST-MODIFIED: the app reads the whole each time, what is gone is cancelled, and a time of change would tell that a planner is busy with a shift |
| Outlook or Apple | Opens `webcal:`, which more apps know than `webcals:`. An app may ask over http first: the server has to send that on to https, or the address is copied by hand |
| Language | A mail and a link are in the language of the user, else of the employee, else of the company |
| Planned against attended | A row per person per day, by the clock of that person. A shift counts whole on the day it starts, drafts too, as in the other reports. An attendance counts whole on the day of the shift it has most time in common with, by its first 16 hours, and without a shift on the day of the check-in: a night is one night, and who forgets to check out is not there the next day |
| Not there | No attendance that touches a shift of that day, once the shift has started: a night cut in two is there on both days, its hours on one. Who is still there is there, their hours come with the check-out. The absence that Odoo writes down itself, a second long, is nobody there |
| Who reads planned against attended | Planners, and officers of Attendances the people they approve. An employee nothing |
| Time off that is asked for | On the timeline, lighter; no conflict, and no fewer hours until it is approved |
| Hours sold | A unit is an hour, days go by the ratio of the units. Only services with Plan Shifts on the product, of confirmed orders. What was delivered without a shift needs none |
| Plan, from To Plan | Starts at the first working hour of the delivery date of the order, else of the next working day, by the working hours of the company, for as many of them as there are to plan |
| An order that is cancelled | Its shifts stay, as somebody may already be on the way: the planner is told how many are still to come, and there is a filter Order Cancelled |
| Planned hours on a task and project | For planners and who approves timesheets: they count drafts, and on a task they are often of one person |
| Two planners on one shift | Who drags what somebody changed meanwhile is refused, and the timeline is read again |
| My Schedule | Opens with cards of what is coming, on a desk too: a calendar of this week is empty for who works next week |
| Settings | Need Odoo's own Settings right, as in every app |
| Templates on the form | Those of the roles of the person and of the shift, and those without a role; without any role all. Only planners read them, as a name can hold a project |
| Another template on the form | Takes away what the one before filled in. The role, project or task the planner or the row chose stays |
| A template for a project | Offered to every planner of its company, also who may not open the project: shifts show its name too |
| Save as Template | A tick on the form, done on Save, for the Administrator as templates are theirs. The same times, role and project are the same template |
| Several days at once | Ctrl and drag on the timeline, over more rows too, or in the month of the calendar, on a desk: at the times of the template, else at the hours of the person. All of them or none, all drafts |
| A template on a drag over days | A shift on every day of it: the form says Every Day Until, and emptied it is one shift. Without a template it stays one long shift |
| Somebody else on a shift | The role that is there stays, also when that person does not have it: it is the same work. A shift without a role gets theirs, and so does a form that is not saved yet. Not a conflict |
| Flexible hours | As much as a colleague with fixed hours and the same contract; a day off takes the hours of a day. Nothing is outside working hours. Without a calendar no hours to count against are shown |
| Printing | The week on the screen with its filter, drafts too, marked Draft and Changed; the filter Published leaves drafts out. A night is on the day it starts. Time off is not printed, as only planners see it |
| By Project, By Sales Order | A row for every open project, and for every order with something to plan. A new shift on the row of an order is for its line with something to plan; with more of those the form asks which. Days chosen in the rows of several orders are refused when one of them has more lines: plan that one on its own |
| Progress of a shift | Hours of timesheets of that person, day and project or task, against its hours, once it started. One hour counts for one shift, that of the task first. Only for who approves timesheets |
| Splitting a shift | The rest is a draft on its own, also of a repeat. The employee sees the whole until the planner publishes. A question to swap is about both parts, and a copy of the whole in another week stands for both |
| Not there | A chatter on a shift, changes of a colleague live on the screen |

## The timelines of other apps

| About | Choice |
|---|---|
| Dragging one of several that are selected | All of them by the same time, or together from one row to another; from several rows only in time. All or none, with one message. Of a series only the selected ones change. A resize and a copy stay of one |
| The period of a timeline | Kept for Back in the browser and F5 when somebody went to it. The one with today in it is not kept, so that a tab left open does not publish an old week. From a menu it opens on today |
| A bar in a month | The hour it starts, then the text, without what the row says |
| Where | In the view switcher after the calendar, and Manufacturing > Planning, where Odoo has its lists of the same. Records of their own: Odoo's actions are as before once a module is gone |
| Hours on a row | Of a task its allocated hours, divided over its people, against the working hours of that week. Shifts of Planning are not added: `pan_planning_project` compares the two |
| Rows of people | Who is a user of Project in the company, also with nothing to do, and who has a task in the search |
| Time off on tasks | Approved, grey, without a reason. A task over it has a sign and says On Leave with the days, for who may read that absence by Odoo's rules: with Time Off everybody in the company, without it only who is away. What is only asked for is for planners of Planning |
| How long a task takes on an empty spot | One day, or with more allocated hours than a day has as many working days as they need, by the calendar of each of its people and without their days off. Two people share the hours. In a week, month or year the spot stands for its whole day. Who drew more than a day, or promised a deadline, keeps it |
| Start and end of a task | Planned Start is ours, the end is Odoo's Deadline. A task without one of the two is not on the timeline, and is chosen for an empty spot |
| A deadline is a promise | Choosing a task for a spot keeps its deadline, unless the spot is after it. Dragging or resizing the bar does change it |
| What waits for what | Odoo's Blocked By, as lines between bars on the screen. Only what is still open counts |
| Conflict of a task | It starts before the deadline of one it waits for. Red line, a sign on the bar, words on the form. Nothing moves by itself |
| Moving what waits along | After a drag, or a new line, one question that names the tasks. Yes moves the open tasks that wait and start too early now, and those that wait for them: to the first moment their people work after the last one they wait for, as many working hours long as they were, so over days off, and with their deadline. Without hours for it a task keeps its length on the clock. Never earlier than it was. Work orders, and tasks the user may not change, stay, and the question says so |
| Two at once with that | The server works it out again, with the tasks locked, and refuses when the outcome is not what was offered. There is no undo: the question comes first, and nothing moves without it |
| Drawing what waits for what | Writes Odoo's Blocked By, only in a project with Task Dependencies. Odoo refuses the circle, in its own words |
| Late | Red: a task that is open after its deadline |
| A deadline before the start | Refused, with the name of the task. Where the start is not on the screen it is taken away, and the task is to plan again: a customer in the portal, and a task that the calendar gives a day |
| Deleting a task | Not from the timeline, where it reads as taking it off the plan. On the form, as ever |
| Milestones | A flag on the end of their day: over all rows in one project, on the row of the project when there are more |
| Deadline of a project | A flag as a milestone, named Project Deadline. Dragging a task past it is allowed: it is a sign, not a rule |
| Projects | From Odoo's Start Date to its Expiration Date, per project manager, in the view switcher of Projects. One without dates is not a bar; its manager has a row. Who drags is up to Odoo: Project administrators |
| Late project | Red: after its end date, unless it is Complete, in a folded stage, or all its tasks are done. The bar fills with the tasks that are done, as on Odoo's card |
| Milestones of projects | On the row of the project's group, with the name of the project. With rows in rows they are left out: the row would not be clear |
| A repeated task | The next one starts as much later as its deadline is |
| Moving a work order | Odoo's own write: the length follows the work center's hours, and so does the reservation. The order then lasts from its first work order to its last, as after Odoo's Plan, and its components and product with it. One that has started stays |
| Conflict of a work order | What Odoo says of it in the list, and a start before one it waits for is finished. Red |
| Moving a manufacturing order | Odoo drops the plan of its work orders then. The timeline plans them again from the new start, by Odoo's own Plan. It moves in time only: its product is its product |
| An order to plan | Dashed, as a draft: its work orders have no time yet, and Odoo's form has the button Plan. Planned is in the details |
| A work order without a plan | Not on the timeline: Odoo plans the whole order with Plan |
| Attendances | In Attendances > Overview, after the list. Red is Odoo's own error: longer than 16 hours, or no check-out for a day. The colors, the extra hours and who may change what are Odoo's |
| Who is still there | The bar runs on to now. Dragging it changes the check-in only: nobody is checked out by a drag, that is done on the form or by themselves |
| An attendance of somebody else | Is not dragged to another row: it is theirs. The form can change the employee, as ever |
| Rows of attendances | Everybody whose attendances the user handles, also who was not there. With a filter on attendances, such as Errors, only who has one |
| Event tracks | A drag writes start, end and duration together: with an end alone Odoo keeps the length and moves the start. Every location has a row for who may read locations. Not published is dashed |
| From an event to its tracks | The timeline opens on the first day of the event, and so does Odoo's calendar |
| Maintenance | Scheduled Start to Scheduled End. Red: open after its end. Done and Cancelled stay where they are, also for an old screen. A request without a time is chosen for an empty spot |
| Rows of technicians | The members of the teams, also with nothing to do, for an Equipment Manager. Somebody else sees their own requests, as in the list |
| Hours of maintenance | Not added up on a row: Odoo's duration runs through the night |
| Time off | Odoo's own Overview, so who sees whom is up to Odoo. The type only for officers of Time Off, everybody else reads Time Off. A refused one, which the filters hide at first, is red. Nothing is changed there |

**One start for a task that is done in the field.** Looked at 2026-12-26: Open Field Service plans the work orders of OCA's
`fieldservice` (`fsm.order`, `scheduled_date_start` and `scheduled_date_end`), not tasks. OCA's `fieldservice_project`
puts such orders on a task, so a task could get a start here and another one there. Choice: the work order decides. A task with
planned work orders takes its Planned Start from the first of them, and on the form and the timeline it cannot be changed; its deadline
stays its own. Without `fieldservice_project` there is nothing to compare, and there is no dependency either way.

## The timeline itself

For every model with this view; which of it an app switches on is up to that app.

| About | Choice |
|---|---|
| Split | At a quarter of an hour in a day, between two days in every longer scale: there a click cannot mean a time. The first part stays the record, the rest is a copy |
| What waits for what, by hand | Off unless a view names the field to write. The circle is the model's to refuse, so that the words are the same as on the form. With a finger or the keyboard on the form: the line is too thin to aim at |
| After a change | At most one question, in a notification of 15 seconds. Nobody answers it: nothing moves |
| A quarter | Whole weeks, a column each, also those that start or end outside it |
| A period of one's own | Drawn as the scale that fits its length, two years at most. Kept in the browser, as the scale |
| Selecting | Ctrl or Shift with a click or a drag, as dragging over empty time makes a record. Not with a finger, where a tap opens and a long one drags. One form for the selected days, as Odoo's calendar has it |
| Printing | From the browser. All rows, no lines between bars: where a row goes to the next page they would point beside it |

## For the modules that connect

What `pan_planning_holidays`, `_project` and `_sale` need is here, so they override and copy nothing. The methods of
`resource.resource` are in `pan_web_gantt_resource`, those of the view in its [README](../pan_web_gantt/README.md):

| Hook | For |
|---|---|
| `resource.resource._pan_get_row_info(start, stop)` | Working hours and grey days per resource, up to 62 days; `res.users._pan_get_user_row_info` the same per user |
| `resource.resource._pan_get_end(start, amount, whole_day)` | The end of the working day on which so many hours are worked, days off left out |
| `resource.resource._pan_get_leaves(start, stop, own=True)` | Everything that keeps somebody away, `{id: [(start, stop, reason)]}`; conflicts, capacity and grey days follow |
| `resource.resource._pan_get_closed(...)` | What is only drawn, such as a request that waits for approval: `(start, stop, reason, True)` is drawn lighter |
| `resource.resource._pan_get_leave_reason(leave)` | What a planner reads of one |
| `pan.planning.shift._get_copied_fields()` | Fields a copy, a repeat and a duplicate take along, such as a task or an order line |
| `pan.planning.timeline._pan_gantt_row_info(...)` | A note, an image or other capacity on a row; `_pan_gantt_rows` for rows of its own. The shift and the schedule both inherit it |
| `pan.planning.template._get_details()`, `_get_shift_fields()` | What the name of a template says besides its times, and which of its fields a shift gets |
| `pan.planning.timeline._get_row_domain(field, domain)` | The filter of the timeline as one on the rows of that field |
| `pan.planning.shift._get_told_fields()` | A field employees see, and the `sent_` field that keeps it as it was sent. The schedule and the cancelled shift need a field with the same name |
| `pan.planning.shift._get_mail_details(values)` | What a mail and the page of a link say of a shift, besides when and the note |
| `pan.planning.shift._write_shifts(values)` | Writing without the question about repeats |
| `pan.planning.shift._auto_plan_period(start, stop, domain)` | What Auto Plan does on the timeline, for a module that has more to plan there |
| `sale.order._pan_auto_plan()`, `sale.order.line._pan_auto_plan()` | Draft shifts for the hours still to be planned of confirmed orders, with the role of the product |
| `..._pan_auto_plan(start, stop, units=None, among=None)` | The same for exactly that period (UTC), such as a rental: one resource per unit, or `units` of them, only from `among` (`{line: resources}`), less what the line has shifts for already: shifts one after the other, as after a split, are one unit (`_pan_get_tracks()` on the shifts). What is sold by the hour or day is one unit. Working hours and closing days do not count for a material. Both give `{"shifts": ..., "left": {line: (amount, reason)}}`: `left` is empty when everything fitted, and nothing is made for what did not. The caller needs the rights of a planner, or `sudo()` |
| `Availability(resources, start, stop).get_refusals(...)` in `pan_planning/availability.py` | Every reason why a resource cannot have a shift then, `without` the shifts that ask |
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
| | `publication_warning` | `to_resend`. A published shift without it needs nothing more. With it, fill `sent_company_id`, `sent_resource_id`, `sent_start`, `sent_stop`, `sent_role_id`, `sent_note`, `sent_hours` and `sent_properties` with the same values as the shift, or its employee does not see it until the next Publish. That one mails Changed, without what it was: Enterprise does not keep that |
| | `recurrency_id` | `repeat_id`, with `repeat_index` counted from the first shift; `first_step` of the repeat is 0 |
| | `was_copied` | None: `copied_from_id` needs to know from which. Copy Previous Week sees that the same shift is there |
| | `previous_template_id`, `template_reset` | None: they undo a choice on the form while it is open |
| | `access_token` | None: old links stop. A new one is a `pan.planning.link`, a calendar address a `pan.planning.feed` |
| | `sale_line_id`, `sale_order_id` | `sale_line_id` of `pan_planning_sale`; `sale_order_id` follows from it but is stored: fill both in SQL |
| `planning_role` | `id`, `name`, `color`, `sequence`, `active` | `pan.planning.role`, the field with that name |
| | `slot_properties_definition` | `shift_properties_definition` |
| `planning_slot_template` | `id`, `sequence`, `active`, `role_id`, `start_time`, `end_time`, `duration_days` | `pan.planning.template`, the field with that name |
| | `project_id` | `project_id` of `pan_planning_project` |
| `planning_recurrency` | `id`, `company_id`, `repeat_interval`, `repeat_unit`, `repeat_until`, `repeat_number` | `pan.planning.repeat`, the field with that name |
| | `repeat_type` | `repeat_type`, `x_times` becomes `number` |
| | `last_generated_end_datetime` | None: `next_start` and `last_index` follow from the shifts there are |
| `planning_planning` | `id`, `company_id` | `pan.planning.sending`; who got it is not in this table, so `line_ids` stays empty |
| | `start_datetime`, `end_datetime` | `first_day`, `last_day`, by the clock of the company |
| | `include_unassigned` | `include_open` |
| | `access_token` | None, as above |

Of the timelines of other apps, one column has a new place. What Manufacturing, Time Off, Attendances, Events and Maintenance show
are columns of Community, which are there already:

| Table | Column | Place, or why not |
|---|---|---|
| `project_task` | `planned_date_begin` | `pan_planned_start`. One after the deadline cannot be: leave it empty and say so |
| | `date_deadline` | Community's own, the end |

## Rules

Our fields on others' models carry `pan_`. Odoo Enterprise's code is never opened, copied or quoted, and neither is
the code of other vendors' apps for the same job: work from this page, the public user documentation, Community's code and
the OCA's (with its licence and credit). Public repository: no customer names. English, no em-dashes. A Python file stays under
500 lines. Standard Odoo words and widgets, no explaining sentences on the screen.
