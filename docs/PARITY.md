# Parity with Odoo Enterprise

What the public Odoo 19 documentation says Enterprise does, against what is here. Sources: the pages Planning, Project
(milestones, dependencies), Time Off, Attendances, Work centers, Event tracks and Studio's Gantt view of the
[documentation](https://www.odoo.com/documentation/19.0/applications/services/planning.html). Nothing was read of Enterprise itself.

`there`, `partly`, `building`: on this branch, not proven yet; `not doing`: with the reason. How each was proven is in [SCENARIOS.md](SCENARIOS.md).

## Planning

| Feature | Here | Remark |
|---|---|---|
| Shifts for employees and materials, open shifts | there | |
| Roles with their resources, a default role | there | |
| Services on a role | there | On the role and on the product |
| Property fields per role | there | |
| Working hours, allocated time and percentage | there | |
| Flexible hours | there | Somebody without fixed hours has capacity, and can be planned at any time |
| Shift templates | there | From and To instead of start and span: what a planner reads on the wall |
| Templates on the shift form by one click, only those of the role, Save as Template | there | Save as Template is for the Administrator |
| Project on a template | there | |
| Schedule by resource, by role | there | |
| Schedule by project, by sales order | there | |
| Timeline: drag, resize, duplicate | there | |
| Split a shift | there | |
| Draft striped, published full, time off grey | there | A draft is dashed |
| Progress of a running shift from timesheets | there | For who approves timesheets |
| What was just copied stands out | there | |
| Repeats, six months ahead, period in the settings | there | |
| Publish and Save on one shift | there | Publish on the form |
| Mail to who has a login and who has not | there | |
| Who has no login takes, swaps and gives back shifts | there | On the page of their link, when the company allows it |
| Auto Plan open shifts by role, time off, hours and contract | there | Says why what is left is left, and has Undo |
| Auto Plan makes shifts for sold services | there | On the timeline, in To Plan and on the order |
| Copy Previous Week | there | |
| Ask to switch, unassignment | there | Off until the company allows it |
| Shifts in one's own calendar app | there | An address to subscribe to, which follows changes |
| Planned against worked hours | there | By timesheets and by attendances |
| Printing the week | there | |
| Work entries for payroll from shifts | not doing | Community has no payroll |
| Changes of a colleague live on the screen | not doing | The documentation promises it nowhere; who drags what was changed is refused and sees the new state |

## The Gantt view

| Feature | Here | Remark |
|---|---|---|
| For any model, by an arch | there | Without Studio: a developer writes it |
| Day, week, month, year | there | |
| Quarter and a period of your own | there | |
| Totals, unavailability, progress, milestones | there | |
| The deadline of the project as a mark | there | |
| Make a dependency by dragging from bar to bar, remove it on the line | there | On tasks, where the project has Task Dependencies |
| Move what comes after along | there | On tasks. Asked for, never by itself; over days off, as many working hours long |
| Several cells at once | there | New for several days in a week and a month |
| On My Dashboard | there | |

## On other apps

| App | Here | Remark |
|---|---|---|
| Project: tasks | there | |
| Project: projects | there | Per manager, customer, stage or tag, with progress and milestones |
| Project: the timeline for a customer in the portal | not doing | The documentation does not promise it: a customer has Odoo's list of tasks, and My Tasks in a shared project. A timeline tells who works when and for whom, which is not for customers |
| Manufacturing: work orders and orders | there | |
| Time Off | there | |
| Attendances | there | |
| Events: tracks | there | |
| Maintenance | there | By technician, team and equipment |
| PLM | not doing | Belongs with Open Quality and PLM; the view is ready for it |
| Payroll: work entries | not doing | Community has no payroll |
| Field Service, Rental | there | In their own repositories, on this view |
