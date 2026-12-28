# Scenarios

What a planner of a small company does with this app, what the employee sees of it, and what goes wrong. One line is
one expectation somebody can check. `must`: a user leaves over it. The last column says how each was run:

- `todo`: not run yet
- `unit`: an Odoo test; `js`: a JavaScript unit test; `http`: an Odoo test over HTTP or RPC
- `both`: an Odoo test with two transactions at the same moment
- `E01`: the check with that number in a browser, up to E29, E42, E43 and from E60 in tools/e2e/run.cjs, E30 to E41 in tools/e2e/timelines.cjs
- `hand`: run once on a lab database, not kept as a script
- `✗`: does not do what is expected, with the reason

Lines marked `*` are a choice docs/DESIGN.md did not make; they are in its list of choices.

## Making a schedule

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| P01 | Planner | Opens the app | This week, a row for everybody, open shifts on top | must | E01, unit |
| P02 | Planner | Drags over a free day | A shift at that person's working hours, saved from a short form | must | E02, unit |
| P03 | Planner | Drags a shift to another day, or to somebody else | Moved, same time on the clock | must | E03, E04, js |
| P04 | Planner | Drags the end of a shift | Longer or shorter; hours follow | must | E05, js |
| P05 | Planner | Does the same with the keyboard | Moves and resizes, stays on the bar | | E04, js |
| P06 | Planner | Rests a finger on a shift and drags it | Moves; a quick swipe scrolls | | js |
| P07 | Planner | Plans 8:00 to 17:00 for somebody with an hour's break | 8 hours; half of it at 50% | must | unit |
| P08 | Planner | Plans Thursday to Tuesday | The working days in it, not the weekend | must | unit |
| P09 | Planner | Plans a machine | As a person, without a mail | must | unit |
| P10 | Planner | Uses a template from 22:00 to 6:30 | Ends the next day | must | unit |
| P11 | Planner | Adds fields to a role, fills them on a shift | Copied and repeated with it | | unit |
| P12 | Planner | Copies last week | Same people, same day and time, as draft; also over the clock change | must | E08, unit |
| P13 | Planner | Copies twice, or from two tabs | No doubles | must | E08, unit, both |
| P14 | Planner | Copies a week with a repeat in it | The repeat is not doubled * | must | unit |
| P15 | Planner | Copies with a filter on | Only what is on the screen * | must | unit |
| P16 | Planner | Makes next week for ten people | Within five minutes | must | script: 50 shifts made and published with 9 clicks and 2 drags in 10 seconds; one by one it was 156 clicks, about five minutes; no person was timed |
| P17 | Planner | Opens a month with 100 people and 5,000 shifts | Within two seconds | must | hand: 1.4 to 1.7 s |
| P18 | Planner | Works on a phone | The same timeline, a tap opens the details | | E20 |
| P19 | Planner | Works in the same week as another planner | Sees the other's shifts after a reload, not by itself | | ✗: not live |
| P25 | Planner | Copies to a week that was already copied in another Odoo | No doubles; two open shifts at once stay two | | unit |
| P21 | Planner | Lets go of a shift outside the timeline | Nothing moves | must | E23, js |
| P22 | Planner | Moves a shift while the network is gone | Back where it was | must | E23, js |
| P23 | Planner | Types in the field for a template | Finds it by time or role | must | unit |
| P24 | Planner | Adds a person from Planning | Made in Employees; machines have a list of their own | | unit |
| P20 | Planner | Prints the week | One page to hang on the wall for 15 people, more pages each with the days on top; what is on the screen, drafts marked | | unit; hand: 22 rows on one page, 100 people on 13 |
| P27 | Planner | Presses a template on the form | Times, role and project are filled in; only those of the role are there | | unit, hand |
| P28 | Administrator | Ticks Save as Template | One template of these times and role, or the one that is there already | | unit |
| P29 | Planner | Chooses days in the calendar and a template | A draft on every day, by the clock of the person, also over the clock change | | js, unit, hand |
| P30 | Planner | Plans somebody with flexible hours or without a calendar | Hours are the length of the shift, nothing is outside working hours; hours of the contract on the row | | unit |
| P33 | Planner | Presses another template | What the first filled in goes, what the planner or the row chose stays | | unit |
| P34 | Planner | Copies a week, splits a shift of it, copies again | Nobody twice: the copy stands for both parts | must | unit |
| P35 | Planner | Drags with Ctrl over days of several people, chooses a template | A shift on each day for each | must | js, unit; hand, 1440 |
| P36 | Planner | Drags over Monday to Friday, then chooses a template | Five shifts, and the form says so before saving | must | unit; hand, 1440 |
| P37 | Planner | Drags an open shift onto somebody without its role | The role stays | must | unit |
| P38 | Planner | Chooses days on the row of an order with several lines | The form asks which line; rows of several orders: refused with the order to do on its own | must | js, unit; hand, 1440 |
| P31 | Planner | Splits a published shift, or one of a repeat | Two parts with their own hours; the employee sees the whole until Publish, the repeat goes on | | unit, http; hand with the key S |
| P32 | Planner | Copies last week | The copies stand out, the rest is lighter | | unit, hand |
| P26 | Planner | Drags a shift that somebody else changed meanwhile | Refused, and the timeline shows it as it is now | must | E28, js, unit, both |

## Auto Plan

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| L01 | Planner | Presses Auto Plan on the timeline | The open shifts of that period and filter go to who has the role and is free | must | E42, unit |
| L02 | Planner | Does so with somebody who is off, booked, at the end of the contract, over their hours or of another company | Never chosen; no shift that is given has a conflict | must | unit |
| L03 | Planner | Has more people for the same shifts | A default role first, then who has the least of their hours * | must | unit |
| L04 | Planner | Has open shifts nobody can do | Still open, and told how many and why | must | unit |
| L05 | Planner | Has a shift without a role, or somebody with flexible hours | Left out, and told * | | unit |
| L06 | Planner | Thinks better of it | Undo, except what was changed, published or deleted since | must | E42, js, unit |
| L07 | Planner | Does it for published open shifts | Nobody sees it before the next Publish | must | unit |
| L08 | Planner | Does it for one shift of a repeat | Only that one; the repeat goes on | must | unit |
| L09 | Planner | Presses it in two tabs, or while an employee takes a shift | Every shift once, nobody twice at the same time | must | both |
| L10 | Planner | Plans 300 open shifts over 100 people in a month with 1,000 other shifts | A few seconds | must | hand: 1.7 to 2.3 s on the server, drafts and published; 4 shared CPUs |
| L11 | Planner | Presses it on an order, or in To Plan for some lines | Draft shifts per working day from the delivery date or the next working day * | must | E43, unit |
| L12 | Planner | Does so from two tabs | The shifts of an order once | must | both |
| L13 | Planner | Does that for 100 order lines of 20 hours, with 100 people | A few seconds | | hand: 1.7 s on the server |
| L14 | Open Rental | Asks for two rooms from Friday evening to Monday morning | Two different free ones for exactly that time, or what did not fit and why | must | unit, and the tests of Open Rental |
| L15 | Two sellers | Rent out the last one at the same moment | One gets it, the other hears that it did not fit | must | both |
| L16 | Employee, portal, seller | Calls it over RPC | Refused | must | http, unit |
| L17 | Planner | Uses it on a phone | Under the three dots, with the same message | | hand, 390 wide |
| L18 | Planner | Filters the timeline on a name, a department or materials | The open shifts stay; Auto Plan, Copy, Publish and Print take what is on the screen * | must | unit |
| L19 | Planner | Gets Outside Working Hours or No Role | Told what to change, or which product has no role | | unit |
| L20 | Rental | Asks for two rooms while the planner split the shift of the first | The second room is still found | must | unit |
| L21 | Planner | Presses Planned on an order, and New | On the line of that order, with its role; with more lines the form asks which | must | unit |

## Conflicts

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| C01 | Planner | Plans somebody twice at once | Marked on both, not blocked | must | E06, unit |
| C02 | Planner | Plans two halves of 50% | No conflict | must | unit |
| C03 | Planner | Plans somebody who is off, or on a closing day | Marked; the day is grey on the timeline | must | unit |
| C04 | Planner | Plans in the evening or the weekend | Told on the shift, not counted as a conflict * | | unit |
| C05 | Planner | Plans more hours than the contract | Marked, with both numbers | must | unit |
| C06 | Planner | Filters on conflicts | Only those, in the period on the screen | must | E07, unit |
| C07 | Planner | Plans somebody in another time zone | Judged by that person's clock | must | unit |
| C08 | Planner | Plans somebody whose contract has not started | A row without hours, no error | must | unit |
| C09 | Planner | Plans somebody whose leave was approved in Time Off | Marked with the leave | must | E24, unit |
| C10 | Planner | Plans somebody who asked for leave, not approved yet | On the timeline, lighter; no conflict | | E24, unit |

## Repeating

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| R01 | Planner | Repeats every week, 4 times | 4 shifts | must | E11, unit |
| R02 | Planner | Repeats until a day | That day counts | must | unit |
| R03 | Planner | Repeats without an end | 6 months ahead, a job makes the rest * | must | unit |
| R04 | Planner | Repeats over the clock change | Same time on the clock; a night is an hour shorter | must | unit |
| R05 | Planner | Repeats for somebody in New York | By the clock of New York | must | unit |
| R06 | Planner | Repeats on the 31st every month | The last day of a shorter month, then the 31st again | | unit |
| R07 | Planner | Moves one | Asks: this shift, or this and later | must | E12, js, unit |
| R08 | Planner | Changes later ones after one was changed by itself | That one stays | must | unit |
| R09 | Planner | Deletes this and later | Gone, and they do not come back | must | E13, unit |
| R10 | Planner | Deletes one | Does not come back | must | unit |
| R13 | Planner | Changes later ones of a repeat on the 31st, or of one at 02:30 | The 31st and 02:30 stay | must | unit |
| R14 | Planner | Gives this and later of somebody who left to a successor | All of them | must | unit |
| R15 | Planner | Ends or changes a repeat of more than 999 times | Ends there | | unit |
| R11 | Job | Runs twice, or two at once | No doubles | must | unit, both |
| R12 | Job | One repeat fails | The others are made | must | unit |

## Publishing

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| U01 | Planner | Publishes a week | Numbers first; one mail per person | must | E09, unit |
| U02 | Planner | Publishes twice, or from two tabs | One mail | must | unit, both |
| U03 | Planner | Changes a published shift | Marked until it is sent; the employee sees the old one until then; the mail says what it was | must | E10, E21, unit |
| U04 | Planner | Gives it to somebody else, or deletes it | Who had it sees it until the next Publish, and is then told it is cancelled | must | unit |
| U11 | Planner | Resets a published shift to draft | Asked first; the employee keeps seeing it | must | E22, unit |
| U12 | Planner | Changes a shift and changes it back | Nobody hears of it | | unit |
| U05 | Planner | Publishes with a filter on | Only what is on the screen * | must | unit |
| U06 | Planner | Publishes for somebody without an address | Named before and after | must | unit |
| U07 | Planner | Mails open shifts too | Everybody with that role | | unit |
| U08 | Employee | Reads the mail | Own language, own clock | must | unit, on Dutch |
| U13 | Employee | Uses the screens or a link in Dutch | Dutch, in the words of Odoo | | E27, http |
| U14 | Planner | Somebody takes, gives back or asks to swap | Told in Odoo or by mail, once | must | unit |
| U09 | Employee | Reads the mail in Outlook, Gmail, a phone | Looks right | must | todo |
| U10 | Planner | Looks up what was sent to whom | A list per sending | | unit |
| U15 | Planner | Deletes a published shift | The row of that person says that it was not sent | | unit |

## Employees

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| M01 | Employee | Opens My Schedule on a phone | Own published shifts, no drafts, nobody else's | must | E15, http |
| M02 | Employee | Takes an open shift | Theirs at once * | must | E16, http |
| M03 | Employee | Takes one while planned, off, or without the role | Refused, with the reason | must | unit |
| M04 | Two employees | Take the same shift at once | One gets it, the other reads that it is not free any more | must | both |
| M05 | Employee | Taps Take in two tabs on two shifts at the same time | Gets one | | both |
| M06 | Employee | Asks to swap | Stays theirs until a colleague takes it; then told by mail | must | E17, unit |
| M07 | Employee | Gives a shift back | An open shift again, until some days before | | unit |
| M08 | Employee | Does so where the company does not allow it | Refused | must | unit |
| M09 | Employee | Looks for colleagues | Not there, unless the company opens it | must | E18, unit |
| M10 | No login | Opens their link | Their published shifts, nothing else | must | E19, http |
| M11 | Stranger | Opens an ended, withdrawn or guessed link | Not found: one sentence, the same for each of them | must | E19, http |
| M12 | Employee | Puts the schedule in their own calendar app | Follows changes once they are published | | E60, http; not in Google, Outlook or Apple themselves |
| M15 | Employee | Renews or withdraws the address, or leaves; the company turns it off | The address is not there any more | must | http, unit |
| M16 | Planner, colleague | Looks for somebody's calendar address | Not there, over RPC and in the log neither | must | http, unit |
| M17 | No login | Takes, asks to swap, keeps, gives back on the page of their link, on a phone and without JavaScript | As with a login; the planner is told | must | E61, http, unit |
| M18 | No login | Does so where the company only shows schedules | No buttons, and refused | must | http |
| M19 | Mail scanner | Opens every address in a mail and on the page | Nothing changes | must | http |
| M20 | Stranger | Sends the form with a guessed, ended or withdrawn link, or without its token | Refused | must | http |
| M21 | Two people | Take one shift at once, one with a link and one with a login | One gets it | must | both |
| M22 | Planner | Opens somebody's link while logged in, to try it | Reads it, can do nothing in their name | must | http |
| M23 | No login | Gets the mail of Publish | With their link; the same one in the next mail | must | unit |
| M24 | Employee in a hurry | Taps Take, Give Back or Ask to Swap, and taps again as the next shift slides under the finger | Reads which shift it was; the second tap does nothing | must | js, http; hand, 390: every button with a second tap 60 to 180 ms after the first, Take with a link after 80 and 150 ms, also without JavaScript; after 0.9 s |
| M13 | Portal user | Opens Planning | Nothing there | must | http |
| M14 | Employee | Opens My Schedule on a desk, with shifts from next week on | Their coming shifts | must | E29 |

## Rights over RPC

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| S01 | Employee, portal | Creates, changes, copies, deletes, publishes a shift | Refused | must | http |
| S02 | Employee | Reads somebody else's shift or their own draft | Refused | must | http |
| S03 | Employee | Reads, filters or sorts on the planner's note | Refused | must | http |
| S04 | Employee | Asks the timeline for more | Only their own and open shifts, no rows, no time off | must | http, unit |
| S05 | Employee | Takes, swaps or keeps in another's name | Refused | must | http |
| S08 | Employee | Reads or searches the shift itself, or what was sent | Refused | must | http |
| S06 | Planner | Works in another company | Refused | must | unit |
| S10 | Planner | Looks for templates of a project of another company | Not there | must | unit |
| S09 | Employee | Reads templates, prints the week, also by its address | Refused | must | http |
| S07 | Planner | Changes roles or templates | Refused; that is the manager's | | unit |

## Around it

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| A01 | HR | Archives an employee | Past shifts stay, coming ones are open drafts * | must | unit |
| A02 | Manager | Compares planned with contract hours | Per person and week, by their own clock | | unit |
| A03 | Anybody | Opens every screen | No error in the browser | must | E14 |
| A04 | Planner | Works from right to left, or in the dark theme | Reads well | | todo |
| A05 | Blind user | Uses the timeline with a screen reader | Can read and move shifts | | todo; names, roles, keys and what is said after a move are there (unit), no screen reader ran |
| A07 | Planner | Plans a shift on a task | Hours on the task and the project, next to the worked ones in a report; the employee sees both names | | E26, unit |
| A08 | Planner | Opens To Plan | Services of confirmed orders until all their hours are planned; planned hours on the order | | E25, unit |
| A06 | Admin | Moves an Enterprise database here | Nothing lost | must | todo: Migrate's part |
| A09 | Planner | Presses Plan in To Plan | On the delivery date, else the next working day, for the hours to plan | | E25, unit |
| A10 | Planner | Has shifts for an order that is cancelled | Is told; they stay until somebody removes them | must | unit |
| A12 | Planner | Opens By Project or By Sales Order | A row for every open project, for every order with something to plan | | unit, hand |
| A13 | Who approves timesheets | Looks at a shift that started | Worked against planned hours in the bar; other planners see nothing of it | | unit, hand |
| A14 | Administrator | Sets the services of a role | The same as on the product, without a right on products | | unit |
| A11 | Planner | Moves a task to another project | Its shifts go along | | unit |

## Tasks on a timeline

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| T01 | Project manager | Looks for the timeline of a project | With the other views, tasks per person, hours against the week | must | E30, unit |
| T02 | Project manager | Clicks an empty spot of somebody | The tasks without a time, and the chosen one is planned there | must | E31, unit, js |
| T03 | Project manager | Plans a task before its deadline, or after it | The deadline stays, or moves along | must | unit |
| T04 | Project manager | Drags a task that others wait for | Only that one moves; the other says what is wrong, with a red line, and there is one question: Move Along | must | E32, unit, js |
| T05 | Project manager | Drags a task of two people from one to a third | The other one keeps it | must | E33, js |
| T06 | Two people | Drag or plan the same task | The second is refused and sees it as it is now | must | E34, unit |
| T07 | Project user | Fills in Planned Start on the form | On the timeline, the list and the calendar; not after the deadline | must | E35, unit, js |
| T08 | Project user | Opens My Tasks on a phone | Own tasks, per project | must | E36 |
| T09 | Project manager | Is late with a task | Red | must | unit |
| T10 | Project manager | Plans somebody who is off | The days are grey, without a reason | must | unit |
| T11 | Project manager | Has milestones | A flag on their day, red when it has passed | | unit, js |
| T12 | Project user | Has a task that repeats, over the clock change | The next one starts as much later as its deadline | must | unit |
| T13 | Project user | Has a task that waits for one they may not see | Reads that it waits, not for what | must | unit |
| T14 | Employee, portal, other company | Reads or plans tasks over RPC | What Odoo lets them read, plan nothing | must | http |
| T16 | Customer | Sets the deadline of a shared task before a start they do not see | Saved; the task is to plan again | must | unit |
| T17 | Project user | Gives a task with a later start a day in the calendar | Saved; the start goes | | unit |
| T19 | Project manager | Has a task over approved leave | A sign on the bar, On Leave with the days in the details and on the form, never why; nothing for who may not read that absence | must | E41, unit |
| T20 | Project manager | Chooses a task of 16 hours for an empty spot | As many working days as that person needs, without their days off; one day without hours | must | E41, unit |
| T21 | Project manager | Does the same over the change of the clock | 9:00 and 17:00 stay so | must | unit |
| T18 | Project manager | Wants a task off the plan | Cannot delete the task by mistake: the timeline has no Delete | must | unit |
| T22 | Project manager | Says Move Along | What waits moves, and what waits for that: no further than needed, over days off, as many working hours long, with its deadline; two people start together | must | hand 1440, unit |
| T23 | Two people | Say Move Along, or drag one of those tasks, at once | One wins, the other is refused; nothing is written over | must | unit, in two transactions |
| T24 | Project user | Moves along what they may not change, or what has work orders | It stays, and the question says so; the name of a hidden task is not told | must | unit; the work orders by a stand-in |
| T25 | Project manager | Draws a line from one task to another, or in a circle | The second waits for the first; the circle is refused in Odoo's words; not where Task Dependencies are off | must | hand 1440, unit, js |
| T26 | Project manager | Looks at a project with an end date | Project Deadline as a flag, apart from the milestones, red when it is late | | hand 1440 and 390, unit |
| T27 | Project manager | Opens Projects on the timeline | Per manager, from start to end date, with progress, late in red and milestones on the row; Templates shows templates | must | hand 1440 and 390, unit, js |
| T28 | Project user | Drags a project | Cannot: only who may change projects, and not over somebody else's change | must | unit |
| T15 | Planner | Has a task with work orders of Field Service | Starts with the first of them, and is moved there | must | hand, with fieldservice_project 19.0.1.0.0.9 |

## Work orders and orders on a timeline

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| W01 | Planner | Opens Manufacturing > Planning | Work orders per work center, hours against the week | must | E37, unit |
| W02 | Planner | Drags a work order | Odoo keeps its length and the dates of the order right | must | E38, unit |
| W03 | Planner | Drags it after the next one, or on top of another | Red, with why | must | E38, unit |
| W04 | Planner | Drags it to another work center | The hours and the reservation go along | must | unit |
| W05 | Planner | Drags a manufacturing order | Its work orders are planned again from there | must | E39, unit |
| W06 | Planner | Drags one that has started | Stays | must | unit |
| W08 | Planner | Drags the first work order past the last, or a middle one | The order, its components and its product get the new first and last moment | must | unit |
| W09 | Planner | Has a work order that waits for two, and moves one of them | Red, with the name of that one | must | unit |
| W10 | Planner | Looks for orders that still have to be planned | Dashed; a planned one is not, and says Planned | must | unit |
| W11 | Planner | Drags a planned order without work orders | Still planned | | unit |
| W12 | Planner | Drags an order of which a part is done | The rest moves, what is done stays | must | unit |
| W13 | Planner | Drags orders over the change of the clock | 8:00 stays 8:00, and the hours of work the same | must | unit |
| W07 | Employee, portal, other company | Reads or moves an order over RPC | Refused, or nothing there | must | http, unit |

## Time off on a timeline

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| V01 | Employee | Opens Time Off > Overview | Who is away, per department; asked for is dashed | must | E40, unit |
| V02 | Employee | Wants to know why | Reads Time Off, also over RPC, by a filter or by a group | must | E40, http |
| V03 | Officer | Looks at the same | The type | must | E40, http |
| V05 | Officer | Takes the filters away | Refused ones are red | | unit |
| V06 | Employee | Is away from Friday to Monday over the change of the clock | The bar and the grey days are whole days, in March and in October | must | unit |
| V04 | Other company, portal | Asks for it | Nothing, or refused | must | unit |

## Attendances on a timeline

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| H01 | Officer | Opens Attendances > Overview, and the timeline there | A row for everybody they handle, worked hours against the working hours, time off grey | must | hand, 1440 and 390 wide; unit |
| H02 | Officer | Looks who is there now | Their bar runs on to now | must | hand, unit |
| H03 | Officer | Looks for errors | Longer than 16 hours, or no check-out for a day: red | must | hand, unit |
| H04 | Officer | Drags an attendance, or makes one by dragging | Check In and Check Out follow, worked hours by Odoo. Over another one: Odoo refuses | must | hand, unit |
| H05 | Officer | Drags somebody who is still there | Only the check-in changes; nobody is checked out | must | unit |
| H06 | Officer | Drags one that was checked out meanwhile | Refused | must | unit |
| H07 | Officer | Drags one of a person they do not approve; an employee their own | Refused | must | http, unit |
| H08 | Employee | Asks the timeline for more | Only their own attendances, no rows | must | http, unit |
| H09 | Officer | Opens a month of 5,000 attendances | Within two seconds | | hand: 127 people, 1.5 to 1.9 s from the click to the bars, of which the server 1.8 s in a shell. 4 shared CPUs at load 6 |

## Planned against attended

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| B01 | Planner | Opens Reporting > Planned and Attended Hours | Per person and week, with the difference | must | hand, 1440 and 390 wide; unit |
| B02 | Planner | Asks who was planned and not there, or there and not planned | A filter for each; a shift to come is neither | must | unit |
| B03 | Planner | Has nights, and people who check in just before or after midnight | Every attendance counts once, on the day of its shift | must | unit |
| B04 | Planner | Looks at the nights of the change of the clock, in March and in October | On the right day, with the hours Odoo counts | must | unit |
| B05 | Planner | Has somebody who forgot to check out | There on that day, not on the next | must | unit |
| B06 | Officer | Opens it | The people they approve, or everybody with that right | must | unit |
| B07 | Employee, other company | Reads it | Refused, or nothing there | must | unit |
| B08 | Planner | Opens it with a year of 100 people, 72,000 shifts and as many attendances | Within two seconds | | hand: the server 0.8 to 1.3 s |

## Event tracks on a timeline

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| K01 | Event user | Opens the tracks of an event, and the timeline there | The first day of the event, a row per location, also an empty one | must | hand, 1440 wide; unit |
| K02 | Event user | Drags a track to another hour and location | The length stays | must | hand, unit |
| K03 | Event user | Makes it longer, or start later | The duration follows, the other end stays | must | hand, unit |
| K04 | Event user | Makes one by dragging | As long as the spot | must | unit |
| K05 | Employee, portal | Moves a track; portal reads one that is not published | Refused; nothing there | must | http |

## Maintenance on a timeline

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| E01 | Equipment manager | Opens the maintenance requests, and the timeline there | A row per technician of the teams, days off grey, late ones red | must | hand, 1440 and 390 wide; unit |
| E02 | Equipment manager | Drags one to another day and technician | Both change, the length stays | must | hand, unit |
| E03 | Equipment manager | Drags one that is done or cancelled, also on an old screen | Stays, or refused | must | hand, unit |
| E04 | Equipment manager | Groups by team or equipment | Rows of those | | unit |
| E05 | Equipment manager | Chooses a request without a time for an empty spot | Scheduled there | | unit, on the server; the screen is that of the view |
| E06 | Employee, other company | Asks the timeline for more | Only their own requests, no rows; no technicians of another company | must | http, unit |

## The timelines and the rest

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| Q01 | Admin | Uses them without Planning | They work | must | E30 to E40 on a database without it |
| Q06 | Admin | Uses Planning without them | It works | must | unit, on a database without Project, Manufacturing and Time Off |
| Q02 | Admin | Uninstalls them | Every action of Odoo opens as before, no field is left | must | tools/uninstall.py, in tools/ci_test.sh: every module out and in again, with data |
| Q03 | Admin | Updates Planning from the version before | Gets the shared module by itself; every shift is as it was, hours included | must | hand, 19.0.1.2.0 to 19.0.1.3.0: 49 shifts, 336.1 hours, each row the same before and after |
| Q04 | Planner | Opens a month with thousands of tasks | Within three seconds | | hand: 5,000 tasks of 200 people in one month, 1,000 waiting for another one, 4 shared CPUs. 1440 and 390 wide: 2.7 to 2.9 s from the click to the bars, at load 3, before the server read them faster. The server alone, at load 4 to 5: 4.3 to 4.9 s before, 1.5 to 2.0 s after (per project 3.4 to 4.2 and 1.1 to 1.6) |
| Q05 | Planner | Opens a month of 2,000 work orders | Within three seconds | | hand, as Q04: 0.7 to 0.8 s |

## In every timeline

Run on a model of the lab, not on shifts.

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| G01 | Planner | Cuts a bar in two with the scissors | Two records, one after the other; refused when somebody changed it meanwhile | | unit; hand, 1440 |
| G02 | Planner on a phone | Cuts a bar in two | Split in the details asks when | | unit; button seen, 390 |
| G03 | Planner | Drags from the dot of a bar to another bar | It waits for the first. A circle is refused in the words of the model | | unit; hand, 1440 |
| G04 | Planner | Clicks the cross on a line | It waits no more | | unit; hand, 1440 |
| G05 | Planner | Drags a bar past what waits for it, where the model asks | One question with a button; nothing moves without a click | | unit |
| G06 | Planner | Looks at a quarter, or from one day to another | The weeks it is in; the days asked for, there again after a reload | | unit; hand, 1440 and 390 |
| G07 | Planner | Selects days of several people and presses New | One form, a record a day for each | | unit; hand, 1440 |
| G08 | Planner | Selects bars and presses Delete | One question, and how many cannot be deleted | | unit |
| G09 | Planner | Presses a button that copies | The copies in full, the rest lighter, until a click | | unit; hand, 1440 |
| G10 | Planner | Adds the timeline to My Dashboard | It works there, with the days on top | | hand, 1440 and 390 |
| G11 | Planner | Prints the timeline | Landscape in colour, every row once, no row cut in two, the days on every page | | unit for the rows; hand: PDF of Chromium, 100 rows, week and month. Other browsers: todo |
| G12 | Planner | Works from right to left | Days, bars, drag and arrow keys turn around | | unit; hand in Arabic, 1440 |
| G13 | Planner | Moves a bar with the keys and leaves the screen at once | It is saved | | unit |
| G14 | Planner in a hurry | Presses Next, a scale, a filter or a group while the one before is still loading | Both, whichever is read first; a read that fails leaves what was there | | unit, with reads held |
| G15 | Planner | Drags a task before one that has to stay | A message without a button says so | | unit; hand, on the project timeline, 1440 |
| G16 | Event manager | Chooses a period of their own in one event, and opens another | The other one opens on its own first day; the period is still there elsewhere | | unit |
| G17 | Planner | Selects several bars and drags one | All move the same, or none and a message says why; they stay selected | | unit; hand, 1440 |
| G18 | Planner | Presses F5, or Back in the browser | The same period; from the menu today | | unit; hand, 1440 |
| G19 | Planner | Looks at a month | The hour each bar starts, and not again what the row says | | unit; hand, 1440 and 390 |
| G20 | Planner | Double clicks a button of the header, or of the question after a change | It runs once | | unit |
| G21 | Planner | Cuts a bar without giving a time | Nothing is cut | | unit |
| G22 | Production planner | Moves several orders or work orders together, on one work center | Each keeps its distance to the others: none lands beside the old place of another | | unit |
| G23 | Officer | Moves two attendances of one person on one day together | Both move, an hour later or earlier | | unit |
| G24 | Planner | Presses F5 in a tab that was open for weeks | Today's week, unless they had gone to another one | | unit; hand, 1440, with the clock three weeks on |
