# Open Planning

Who works when, for Odoo 19 Community. [docs/DESIGN.md](docs/DESIGN.md) is the goal and the decisions; read it first.
One of the open apps, next to Helpdesk, Marketing Automation and others.

## Layout

| Path | What |
|---|---|
| `pan_web_gantt/` | The timeline, a view type for any model. Its arch and hooks: [README](pan_web_gantt/README.md) |
| `pan_planning/` | The app |
| `docs/SCENARIOS.md` | One line per expectation, with how it was run |
| `docs/spikes/` | Measured answers, with what ran |
| `tools/` | The checks below |

A module is a folder at the root with a `__manifest__.py`; the scripts find them that way.

## Checks

```bash
tools/ci_test.sh                                  # Docker: official odoo:19.0 image, with Chrome added
MODULES=pan_web_gantt tools/ci_test.sh            # one module; DEMO=1 for demo data
ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python tools/ci_test.sh   # no Docker
BASE_REF=origin/main tools/ci_version_bump.sh
ruff check . && ruff format --check .             # the version in .github/workflows/ci.yml
BASE=http://127.0.0.1:8069 DB=planning node tools/e2e/run.cjs   # a running Odoo, admin/admin; makes its own data
```

`ci_test.sh` fails on a skipped test, on a module without tests, and when the JavaScript tests did not run in
Chrome. CI does not run the e2e script: run it by hand.

## Rules

- `pan_web_gantt` knows nothing about planning: other apps use it. What only Planning needs goes in `pan_planning`.
- Fields we add to Odoo's models carry the `pan_` prefix.
- Shifts are planned by the clock on the wall: every calculation with days goes through `pan_planning/tools.py`.
- Copy, publish, take and the repeat job are safe with two at once. A change to one of them keeps `test_concurrent.py` green.
- An employee gets nothing over RPC that the screen does not show. A new method without `_` gets a line in `test_rpc.py`.
- Bump `version` in a module's `__manifest__.py` on every change to it. A new stored field with a default on
  `pan_planning_shift` or `pan_planning_repeat`, which the job writes: create the column in a pre-migrate first.
- A scenario in docs/SCENARIOS.md stays `todo` until it ran. README.md promises nothing that is not proven there.
- A test proves behaviour: it fails without the change. Never weaken or skip one to get green.
- Nothing in a test or a lab sends real mail.
- A Python file stays under 500 lines.
- English for code, commits and docs. Short, standard Odoo words on the screen. No em-dashes in user-facing text.
  Public repository: no customer names, hosts, personal data or secrets.

## Odoo Enterprise's code

Odoo Enterprise's code is confidential: never open, search, copy, quote or
summarize it, even if you can reach it. That covers `odoo/enterprise`, `+e`
source archives, the files of an Enterprise database or container, and pieces
of it in a chat, issue or search result. The same goes for another vendor's
app for the same job.

Work from Odoo's public documentation (note the page and the date in
`docs/PARITY.md`), Community's code, OCA code within its licence and with
credit, and what users say they need. Names and types of fields in a database
that is migrated are for the migration only.

If you did see some of it: stop, change nothing in this repository, and report
what you saw. Never remove a `Claude-Session` line from a commit.
