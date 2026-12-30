# Quality checks, cube tests and snags (QC-01)

Asked by Ilan in session, 29 Dec 2026: "build quality checks". Built the same day under autonomous mode.

## Objective and value

Bad work is cheapest to catch before it is covered, and money is held back at handover for defects nobody listed.
Mesiri had tasks, issues and lab certificates on deliveries, but no place to say "this slab was checked", no cube
results, and no list of what is left to fix in a room.

## What was there and is reused

- **Tasks** (rooms, people, dates, photos, history). A snag is a task with `kind = 'snag'`, as
  [tasks-plan.md](tasks-plan.md) section 3 said; there is no second list, reminder or permission rule.
- The `tasks` module switch, the project and site scope and who may write (`CREATE_ROLES`) from the tasks routes.
- Photo storage, the evening reminder run (`application/procurement/alerts.queue_reminders`) and floors and rooms.
- Issues keep their "Quality" kind (leaks, cracks): a problem to talk about, where a snag is a job to finish.

## What it does

| Part | Rule |
| --- | --- |
| Check | A ready checklist (slab, column, footing, block work, plaster, waterproofing, tiling, pipes and wiring, handover) or one's own points, copied onto the check, so changing a list later never changes a past check |
| Point | OK / Not OK / N/A, with a note and a photo. "Was not OK" stays after it is put right |
| Pass | Only when every point is OK or N/A. Named and timed, then locked |
| Cube set | What was poured, grade, cast date; the average strength at 7 and 28 days, each with the lab's report |
| Cube state | Below the grade at 28 days = below grade; under 65% of it at 7 days = an early warning |
| Snag | Photo, room, person, day. Can be made from a point that is not OK |
| Reminder | One WhatsApp message per cube set and age, to project managers and site engineers of that site |

**The cube state is a guide for one set.** IS 456 accepts concrete over several sets with its own margins; the page
help says an engineer decides.

## Changes

- **Database (0572, additive):** `quality_checks`, `cube_tests` (both with tenant isolation); `tasks.kind` (default
  `task`) and `tasks.quality_check_id`.
- **API:** `/quality/options`, `/quality/checks…`, `/quality/cubes…`; `GET /tasks?kind=`; `POST /tasks` takes `kind`,
  `quality_check_id` and a photo.
- **Dashboard:** `/site/quality` (checks, cube tests) and `/site/snags` (the Tasks page for snags, room by room).
- The assistant has no quality tools, like Tasks (decided 9 Nov 2026). **On the phone since 30 Dec 2026 (MOB-36):**
  `apps/mobile/app/quality/`, the same routes; answers wait on the phone when there is no signal.

## Risks and rollback

- A passed check cannot be reopened; start a new one. The person who did the check may also pass it.
- To roll back, revert the code and keep the migration file: the new columns have defaults and nothing else reads
  them. The downgrade refuses while checks, cubes or snags exist, so records are not lost by accident.

## Testing

`tests/unit/test_quality_logic.py` (states, reminder words), `tests/contract/test_quality_contract.py` (check to pass
and lock, roles, site limit, other company, cubes, one reminder, snags), plus a browser run on phone and desktop.

## Later

A company's own saved checklists (TSK-09); a second person to verify a closed snag; a printable check and snag list for
the handover pack (CC-14); checks through WhatsApp if site teams ask for it.
