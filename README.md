# Open Planning for Odoo Community

Who works when, on Odoo 19 Community. The planner drags shifts on a timeline, copies last week, repeats what comes
back, and publishes. Everybody gets one mail and sees their own shifts on a phone.

![The week on the timeline](docs/screens/timeline-week-1440.png)

**In development.** Nothing here is released yet. What the app has to do is in [docs/DESIGN.md](docs/DESIGN.md). What
was tried, and what came out, is in [docs/SCENARIOS.md](docs/SCENARIOS.md): a line that says `todo` or `✗` there is not
proven, so do not count on it.

## Modules

| Module | What | Licence |
|---|---|---|
| `pan_planning` | The app: shifts, roles, templates, repeats, publishing, own schedule, reports | LGPL-3 |
| `pan_web_gantt` | The timeline, a view for any model. [How to use it](pan_web_gantt/README.md) | LGPL-3 |
| `pan_web_gantt_resource` | Working hours and days off on the rows of a timeline | LGPL-3 |

These install themselves once both apps are there:

| Module | What | Licence |
|---|---|---|
| `pan_planning_holidays` | Time off that was asked for on the timeline, before it is approved | LGPL-3 |
| `pan_planning_project` | Shifts on a project and a task, planned hours next to worked hours | LGPL-3 |
| `pan_planning_sale` | Sold services that are still to be planned, planned hours on the order | LGPL-3 |
| `pan_planning_attendance` | Planned hours next to the hours people were there, per person, week and day | LGPL-3 |

These do too, and also work without Planning: install the one you want.

| Module | What | Licence |
|---|---|---|
| `pan_project_timeline` | Projects on a timeline, and tasks with a planned start per person and per project | LGPL-3 |
| `pan_mrp_timeline` | Work orders per work center, manufacturing orders per product | LGPL-3 |
| `pan_holidays_timeline` | Who is away, per department | LGPL-3 |
| `pan_attendance_timeline` | Attendances per employee, against the working hours | LGPL-3 |
| `pan_event_track_timeline` | The tracks of an event, per location | LGPL-3 |
| `pan_maintenance_timeline` | Maintenance requests per technician, team and equipment | LGPL-3 |

## What it does

- **Timeline** of a day, week, month or year, by person or by role: drag, resize, make by dragging, with a mouse, a
  finger or the keyboard. With planned hours against the calendar.
- **Conflicts** are marked and can be filtered: double booked, time off, more hours than the contract. Nothing is blocked.
- **Copy Previous Week** in one click. **Repeats** by day, week, month or year keep their time over the clock change.
- **Publish**: people see nothing new until then, and get one mail with what is new, changed and cancelled.
- **Open shifts** can be taken by who has the role. Swapping and giving back only when the company allows it.
- **Auto Plan** gives open shifts to who has the role, is free and has hours left, and makes the shifts for sold
  services. Undo in one click.
- **Links** to a schedule for who has no login: off by default, and they end by themselves. Taking and swapping shifts there is a
  setting of its own.
- **Calendar feed**: a private address (iCalendar) with somebody's own shifts, for a calendar app that can subscribe to one.
- **Reports**: hours by person, role and week, and against the contract. With Attendances: who was planned and not
  there, and who was there and not planned.

With the timelines of the other apps, each beside the other views of that app:

- **Tasks**: drag them in time and to somebody else, choose one without a time for an empty spot, see milestones, what
  waits for what, and allocated hours against the week. Nothing else moves along; a conflict is red.
- **Work orders and manufacturing orders**: Odoo keeps the plan right when you move one.
- **Time off**: who is away. The type only for who handles time off.
- **Attendances**: who was there and who still is, worked hours against the calendar, and Odoo's errors in red.
- **Event tracks**: drag them to another time or location. What is not published is dashed.
- **Maintenance**: drag a request to another day or technician. What is late is red, what is done stays.

![Tasks per person](docs/screens/project-timeline-1440.png)

## Installing

You need Odoo 19 Community, nothing from outside Odoo.

1. Get this repository on the server, branch `19.0` once there is a release, `main` until then.
2. Put its folder on `addons_path`, next to Odoo's own.
3. Restart Odoo, choose Update Apps List, and install Open Planning.
4. Give planners the right Planner, and who sets it up Administrator. Employees need nothing: with a user linked to their
   employee they see My Schedule.

Publishing sends real mail to real people. Try it on a copy of your database that cannot send mail first.

## Licence

LGPL-3.0 or later, by Pantalytics B.V. Not affiliated with Odoo S.A.
