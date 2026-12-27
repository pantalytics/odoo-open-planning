# Scenarios

What a planner of a small company does with this app, what the employee sees of it, and what goes wrong. One line is
one expectation somebody can check. `must`: a user leaves over it. The last column says how each was run:

- `todo`: not run yet
- `unit`: an Odoo test; `js`: a JavaScript unit test; `http`: an Odoo test over HTTP or RPC
- `both`: an Odoo test with two transactions at the same moment
- `E01`: the check with that number in a browser, up to E29 and E42, E43 in tools/e2e/run.cjs, from E30 to E41 in tools/e2e/timelines.cjs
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
| P16 | Planner | Makes next week for ten people | Within five minutes | must | todo |
| P17 | Planner | Opens a month with 100 people and 5,000 shifts | Within two seconds | must | hand: 1.4 to 1.7 s |
| P18 | Planner | Works on a phone | The same timeline, a tap opens the details | | E20 |
| P19 | Planner | Works in the same week as another planner | Sees the other's shifts after a reload, not by itself | | ✗: not live |
| P25 | Planner | Copies to a week that was already copied in another Odoo | No doubles; two open shifts at once stay two | | unit |
| P21 | Planner | Lets go of a shift outside the timeline | Nothing moves | must | E23, js |
| P22 | Planner | Moves a shift while the network is gone | Back where it was | must | E23, js |
| P23 | Planner | Types in the field for a template | Finds it by time or role | must | unit |
| P24 | Planner | Adds a person from Planning | Made in Employees; machines have a list of their own | | unit |
| P20 | Planner | Prints the week | One page to hang on the wall | | todo |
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
| L14 | Open Rental | Asks for two rooms from Friday evening to Monday morning | Two different free ones for exactly that time, or what did not fit and why | must | unit; Open Rental itself todo |
| L15 | Two sellers | Rent out the last one at the same moment | One gets it, the other hears that it did not fit | must | both |
| L16 | Employee, portal, seller | Calls it over RPC | Refused | must | http, unit |
| L17 | Planner | Uses it on a phone | Under the three dots, with the same message | | hand, 390 wide |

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
| M11 | Stranger | Opens an ended, withdrawn or guessed link | Not found | must | E19, http |
| M12 | Employee | Puts the schedule in their own calendar app | Follows changes | | ✗: not built |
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
| S07 | Planner | Changes roles or templates | Refused; that is the manager's | | unit |

## Around it

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| A01 | HR | Archives an employee | Past shifts stay, coming ones are open drafts * | must | unit |
| A02 | Manager | Compares planned with contract hours | Per person and week, by their own clock | | unit |
| A03 | Anybody | Opens every screen | No error in the browser | must | E14 |
| A04 | Planner | Works from right to left, or in the dark theme | Reads well | | todo |
| A05 | Blind user | Uses the timeline with a screen reader | Can read and move shifts | | todo; names, roles and keys are there |
| A07 | Planner | Plans a shift on a task | Hours on the task and the project, next to the worked ones in a report; the employee sees both names | | E26, unit |
| A08 | Planner | Opens To Plan | Services of confirmed orders until all their hours are planned; planned hours on the order | | E25, unit |
| A06 | Admin | Moves an Enterprise database here | Nothing lost | must | todo: Migrate's part |
| A09 | Planner | Presses Plan in To Plan | On the delivery date, else the next working day, for the hours to plan | | E25, unit |
| A10 | Planner | Has shifts for an order that is cancelled | Is told; they stay until somebody removes them | must | unit |
| A11 | Planner | Moves a task to another project | Its shifts go along | | unit |

## Tasks on a timeline

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| T01 | Project manager | Looks for the timeline of a project | With the other views, tasks per person, hours against the week | must | E30, unit |
| T02 | Project manager | Clicks an empty spot of somebody | The tasks without a time, and the chosen one is planned there | must | E31, unit, js |
| T03 | Project manager | Plans a task before its deadline, or after it | The deadline stays, or moves along | must | unit |
| T04 | Project manager | Drags a task that others wait for | Only that one moves; the other says what is wrong, with a red line | must | E32, unit, js |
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

## The timelines and the rest

| Id | Who | What | Expected | Must | How |
|---|---|---|---|---|---|
| Q01 | Admin | Uses them without Planning | They work | must | E30 to E40 on a database without it |
| Q06 | Admin | Uses Planning without them | It works | must | unit, on a database without Project, Manufacturing and Time Off |
| Q02 | Admin | Uninstalls them | Every action of Odoo opens as before, no field is left | must | tools/uninstall.py, in tools/ci_test.sh: every module out and in again, with data |
| Q03 | Admin | Updates Planning from the version before | Gets the shared module by itself; every shift is as it was, hours included | must | hand, 19.0.1.2.0 to 19.0.1.3.0: 49 shifts, 336.1 hours, each row the same before and after |
| Q04 | Planner | Opens a month with thousands of tasks | Within three seconds | | hand: 5,000 tasks of 200 people in one month, 1,000 waiting for another one, 1440 and 390 wide: 2.7 to 2.9 s from the click to the bars, of which the server 2.2 to 2.5 s (1.6 to 1.8 s per project). 4 shared CPUs at load 3 |
| Q05 | Planner | Opens a month of 2,000 work orders | Within three seconds | | hand, as Q04: 0.7 to 0.8 s |
