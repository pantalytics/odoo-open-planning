# Open Gantt View

A view type `pan_gantt` for any model of Odoo 19 Community with a start and an
end: rows by group, bars you drag, resize and make by dragging, what fits
against what is planned per row, a total per day. Mouse, touch and keyboard.
LGPL-3. It has no menu of its own: another module makes a view with it.

## Example

```xml
<record id="view_booking_gantt" model="ir.ui.view">
    <field name="model">my.booking</field>
    <field name="arch" type="xml">
        <pan_gantt string="Bookings"
                   date_start="start" date_stop="stop"
                   default_group_by="resource_id" default_scale="week"
                   color="color" capacity="hours" label_fields="partner_id,name" show_time="1"
                   dashed="state == 'draft'" warning="has_conflict" readonly="state == 'done'">
            <header>
                <button name="action_confirm_period" type="object" string="Confirm"/>
            </header>
            <field name="partner_id"/>
            <field name="hours"/>
        </pan_gantt>
    </field>
</record>
```

And `view_mode="pan_gantt,list,form"` on the action. The view type is checked
when it is saved: an unknown attribute, a field of the wrong type, a date that is
not stored or a missing date is an error, not an empty screen.

## Attributes

| Attribute | What | Default |
|---|---|---|
| `date_start`, `date_stop` | The date or datetime fields. A stop that is a date counts as the whole day. Required | |
| `default_group_by` | Fields for the rows, outermost first, when the search bar has no group. Required | |
| `scales` | Which of `day,week,month,quarter,year,period`. A quarter shows the whole weeks it is in. `period` is from one day to another, as the user chooses, two years at most | all |
| `default_scale` | The scale it opens with, any but `period`. After that a browser opens a view with the scale somebody used last, and with the days of their own period | the first of `scales` |
| `label_fields` | Fields for the text on a bar, in this order; the field of the row itself is left out. Its old name `label` still works, but Odoo gives that one to translators, and a translated name breaks the view | the name |
| `show_time` | The hours before the text; in a month the hour it starts | no |
| `color` | An integer field (Odoo's 0 to 11) or a many2one | |
| `progress` | A field from 0 to 100, drawn in the bar | |
| `capacity` | A field to add up: per row next to its name, per column below. A field with `hours` or `time` in its name reads as hours | |
| `capacity_split` | `1`: on the rows of a many2many the amount is divided over the values, so that two people do not both get all the hours | no |
| `dashed`, `warning`, `danger`, `readonly`, `fixed_length` | Python expressions over the record: dashed border, warning sign, red, cannot be dragged or deleted, can be moved but not made longer or shorter. A `date_stop` that is readonly, as the server works it out from the start, needs `fixed_length="1"`: without it no bar can be dragged | |
| `depends_on` | A field with the records of the same model that come first: a line from the end of the one to the start of the other, red when the other starts before the first ends. A line shows, it moves nothing | |
| `edit_depends` | The field a line is written to when somebody makes or removes one by hand: a many2many or many2one to the same model, often the one of `depends_on`, or the stored field behind it when that one is computed. The change goes through the model's own `write` on the record that waits; the model refuses a circle, in its own words | |
| `swap` | Many2many fields, by comma. A drag from the row of one value to that of another swaps that one value and keeps the rest. Without it such a bar stays on its row | |
| `plan` | A domain. An empty spot then opens the records it finds without one of the two dates, within the search and for that row (or for nobody yet), and the one chosen gets the time and the row. New is there for who may create | |
| `split` | `1`: a bar can be cut in two. Needs the right to create, and a bar that can be made shorter: not `readonly`, not `fixed_length` | no |
| `fixed_rows` | `1`: a bar moves in time only, never to another row, with the mouse, a finger or the keyboard | no |
| `day_start`, `day_stop` | Hours a new record gets when it is made on whole days, `8.5` is 8:30 | `9`, `17` |
| `ask`, `ask_if` | A selection field the user picks from before a move, resize or delete is saved, for records where `ask_if` holds. A write gets it as a value, a delete as `context[field]` | |
| `create`, `edit`, `delete` | `0` takes it away; without it the user's rights decide | |
| `multi_create_view` | The XML id of a small form, as on a calendar: the selected days get one record each with its values, and with the times above it. Leave the dates and the field of the rows out of the form. Without it only bars can be selected | |
| `form_view_id` | The form of the dialog | the default form |
| `week_start` | The day a week starts on, from `1`, Monday, to `7`, Sunday | that of the user's language |
| `limit` | How many records at most, never above 10,000. Above it the view says so | 10,000 |

`<field>` lists what the details of a bar show; an `invisible="1"` field is only
read. Fields an attribute uses are added by themselves.

A button in `<header>` gets in its context `pan_gantt_scale`,
`pan_gantt_first_day` and `pan_gantt_last_day` (dates of the user, both
included; for a quarter those of its weeks), `pan_gantt_start` and `pan_gantt_stop` (UTC, the stop not included)
and `pan_gantt_domain` (the filter of the search bar).

A button with `class="btn-primary"` stands next to New, the others on the row of the period; on a phone all are under
⋮. One with `display="selection"` is not in the header: it shows beside the count while bars are selected, and is
called on those records.

### What a button changed, in the light

A button that closes with `pan_gantt_highlight` shows those records in full and the rest lighter, until the next load
or a click on the timeline. It works from a method, from a wizard the button opened, and after a notification:

```python
done = {
    "type": "ir.actions.act_window_close",
    "infos": {"pan_gantt_highlight": copies.ids},
}
return done
# or
return {
    "type": "ir.actions.client",
    "tag": "display_notification",
    "params": {"message": ..., "next": done},
}
```

Ids that are not on the screen are left out; when none is, nothing gets lighter.

## On the server

Everything on the screen comes from one call, `pan_gantt_load`, with the rights
of the reader, a drag or resize is saved with `pan_gantt_write`, and a record chosen for
an empty spot with `pan_gantt_plan`, which refuses one that got its dates meanwhile. A bar cut in two
goes through `pan_gantt_split`. A drag of several is one call of `pan_gantt_write_many`: it calls
`pan_gantt_write` for each, all or none, and `_pan_gantt_after` once for all of them. The one in front goes
first: the last one when they go later, the first one when they go earlier.
Methods to override on the model:

- `_pan_gantt_rows(field_name, domain, start, stop)`: the rows that are there
  also without records, as `[{"id": ..., "name": ...}]`. By default it follows
  the field's `group_expand`. Asked when there is one level of rows.
- `_pan_gantt_row_info(field_name, values, start, stop)`: per row
  `unavailable` (`[(start, stop, reason)]`, drawn as closed, and lighter with
  `True` as a fourth value), `capacity`,
  `image` and `note`.
- `_pan_gantt_check_seen(seen)`: whether a record is still what the screen showed
  when it was dragged. `seen` holds the dates, the fields of the rows and the
  many2one fields on the bar, a many2one as its id, a many2many of `swap` as its ids. By default each has to be the
  same, or the user reads "Somebody changed this. The schedule is up to date
  again." and the screen is read again. Raise a `UserError` to refuse for more
  reasons, override without `super()` to refuse for less. What is saved goes
  through the model's own `write`.
- `_pan_gantt_marks(group_by, domain, start, stop)`: days that matter, as
  `[{"at": ..., "name": ...}]`: a flag with a name over all rows, or with `row` on
  the row of that id. A date is the end of that day, a moment is in UTC.
  `danger` draws it red, `done` as passed.
- `_pan_gantt_plan(vals)`: what choosing a record for an empty spot writes. The context has
  `pan_gantt_scale`: in every scale but `day` the spot stands for its whole day. For a period of the user's own that is
  the scale it is drawn as, here and in the defaults of a new record; a button gets `period`.
- `_pan_gantt_after(vals)`: what may have to follow a change by hand. Called on the changed record after a drag, a
  resize, a new or removed dependency and a time for a record that had none, when `vals` are written. It writes
  nothing. Return False, or one question to the user, shown once in a notification with a button; nothing moves
  before somebody clicks it:

  ```python
  def _pan_gantt_after(self, vals):
      late = self.dependent_ids.filtered(lambda other: other.start < self.stop)
      if not late:
          return super()._pan_gantt_after(vals)
      return {
          "message": self.env._("%s start before this one ends.", len(late)),
          "button": self.env._("Move Along"),  # optional, this is the default
          "method": "action_move_after",  # public, called on this record
          "args": [late.ids],  # optional
          "ids": self.ids,  # optional: other records to call it on
      }
  ```

  The method checks rights and state again, as anything a browser calls: time passed since the question. When it
  returns a list of ids, those bars are highlighted. Without a `method` the message is shown without a button. A `UserError` reaches the user as it is.
- `_pan_gantt_split(first, second)`: cuts the record in two and returns the new one. `first` is what shortens this
  record, `{stop field: value}`; `second` is what the copy gets, `{start field: value, stop field: value}`, both as
  strings or dates that `write` takes. By default it writes `first` and then returns `self.copy(second)`. The rights
  to write, the moment and what the screen showed are checked before it is called. Override it where more than the
  time has to be divided, or where the parts have to know each other:

  ```python
  def _pan_gantt_split(self, first, second):
      hours = self.hours
      new = super()._pan_gantt_split(first, second)
      new.hours = hours - self.hours
      return new
  ```

  `ask` is not asked for a split: what it means for a series is up to this method.

The first two, and what a search or a computed field does meanwhile, see
`pan_gantt_start` and `pan_gantt_stop` in the context.

## Hands

| | Mouse | Finger | Keyboard, on a bar |
|---|---|---|---|
| Move | drag; one that is selected takes all that are selected along | rest, then drag | Ctrl + arrows |
| Copy | Ctrl while dragging | | |
| Resize | drag an end | | Shift + left or right |
| Make | drag over empty time, or click | tap | Enter on a row |
| Open | click | tap | Enter |
| Select | Ctrl or Shift + click a bar or a day, or drag over a part | | Ctrl + space |
| Make wait | drag the dot after a bar to the bar that comes after | in the form | in the form |
| Wait no more | the cross on a line | in the form | in the form |
| Split | the scissors under a bar | in the details | S |
| Delete | in the details | in the details | Delete |
| Give up | Escape, or drop outside | drop outside | |

The scissors cut a day at a quarter of an hour, and every other scale between two
days; there they are not on a bar within one day. The details and the key S ask
for the moment, and take any quarter.

Several bars move by the same time, or together from one row to another; from several rows only in time. When one of
them cannot move nothing does, and the user is told. `ask` is not asked then: each gets the first option, so put the
one that changes least first.

The period stays with Back in the browser, a breadcrumb and F5. Only one that somebody went to: the one with today
in it is today's again. From a menu a timeline opens on today, or on
`initial_date` of the context; the scale is remembered, a period of the user's own not where there is an `initial_date`.

A step is a quarter of an hour in a day; in a week a move is by days and a
resize by hours; in a month and a year it is days. A move by days keeps the
time on the clock, also when the clock changes. In a quarter and a year it is days too,
and a period of one's own is drawn, and steps, as the scale that fits: a day, up to
14 days a week, up to 62 a month, up to 190 a quarter, and else a year. In a week a bar fills the half
days it is in; in a month a night belongs to the day it starts on.

## Elsewhere

- **My Dashboard**: Add to Dashboard in the cog menu puts the timeline there, with its filter and group. It opens in
  the scale used last.
- **Paper**: print from the browser. The page is landscape with the colours, all rows, the days again on every page,
  and no row cut in two, unless a row is higher than a page. A month fits the width; the text of short bars is cut
  off as on the screen. Pictures, the filter and the lines between bars are left out. A browser that does not know `@page` names
  prints upright until somebody chooses landscape.
- **Right to left**: the days, the bars and the arrow keys turn around.
- **Screen reader**: a grid with rows, days and bars by name; a move with the keyboard is said.

## What it does not do

- Draw a line to what is not there: only between bars that are both in the period and on
  a row that is open.
- A record without both dates is not shown.
- Select on a touch screen, or days with the keyboard.
- Rows without records only with one level of rows.

## Tests

`tests/` has the Python tests, `static/tests/` the JavaScript ones (Hoot),
which `tests/test_js.py` runs in Chrome as on a desk and as on a phone:
`tools/ci_test.sh` at the root of the repository.

## Measured

100 rows and 5,000 records in one month, everything in it read and stacked, the
same bench as [docs/spikes/timeline.md](../docs/spikes/timeline.md) (Chromium,
4 shared CPUs, one Odoo process), from the click until the bars are there,
three times:

| | web_timeline 19.0 | pan_gantt |
|---|---|---|
| Desk, 1440 wide | 4.1 / 3.9 / 3.7 s | 0.87 / 0.90 / 0.85 s |
| Phone, 390 wide | 13.3 / 11.7 / 10.9 s | 0.67 / 0.88 / 0.84 s |

Of that the server takes 0.2 to 0.3 s. Another scale on the desk takes 0.15 to
0.5 s. Only rows on the screen are drawn: 950 bars, 4,100 elements. This is
the view alone; what a model computes comes on top.

Version 19.0.1.4.0 against 19.0.1.3.0, a like bench on another machine (4 shared CPUs at load 4 to 5), the median of
seven times and after that of three:

| | 19.0.1.3.0 | 19.0.1.4.0 |
|---|---|---|
| Open, desk | 0.80 s | 0.46 s |
| Open, phone | 0.78 s | 0.46 s |
| To the week, to the month | 0.14 s, 0.46 s | 0.12 s, 0.39 s |
