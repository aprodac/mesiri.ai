# Closeout report and handover pack (CC-14, DOC-07)

Asked by Ilan, 29 Dec 2026: "Build closeout report". Built the same day.

**Objective.** When a project ends, one page says what is still open, how the money ended, and what is left at site; and
one download gives the client their papers.

**What existed.** Every figure, each on its own page; the project stages; the `handover` and `test_report` folders. No
page put them together and nothing gathered the client's papers.

## The report (`/cost/closeout`)

- `GET /cost/projects/{id}/closeout`, `/closeout/pdf`, `/closeout/xlsx` (`domains/costing/closeout.py`).
- Composed only from the reads the other pages use, never a second calculation: `budget_for`, `materials_for`, stock
  value, the supplier ledger, work orders, wage sheets (read only), and billing (owed, retention, not billed, variations).
- `left` is what is recorded and not settled. It leaves the list when it is settled on its own page; there is no tick box.
- Who: the roles that see spending. The client's side (contract, bills, retention) is only for the roles that see client
  bills; a project manager gets `client: null`, and neither file has it.
- Assistant: `closeout_report`. It never says a project is ready to hand over, only what is recorded.

## The handover pack

- `GET /projects/{id}/handover-pack` (what it holds) and `/handover-pack/zip` (`domains/documents/handover.py`).
- In: current drawings, approvals, test reports, handover papers, the cube tests' lab reports, and a quality record PDF.
- Never in: contract, BOQ and work order folders, documents marked restricted, replaced revisions, any cost.
- The quality record prints every check and cube as recorded, a low result too.
- A file storage cannot read is named in `Not included.txt`. At most 300 MB, written to disk one file at a time.

## Site photos by room (added 29 Dec, Ilan: "Add room photos")

- `5 Site photos/<floor>/<room>/<day> <work>.jpg`; work sent without a room is in "Other site work"; a site folder on
  top when the photos come from more than one site.
- Which photos: `client_view.view.approved_photos`, the one rule for a photo that may leave the company (work entries
  of days whose site report is approved or sent). No second rule here.
- The newest 20 of a room. Papers go in first; photos stop at 300 MB. What is left out is counted on the page
  (over 20) and in `Not included.txt` (both).
- **Gap found and closed (WA-317, 29 Dec):** production had no photo on any work entry and no work entry at a room (293
  entries). The v3 assistant attached a photo only to an expense. A site photo sent on WhatsApp now goes on its work,
  so the folders fill as site teams send photos; earlier work stays without. The dashboard adds them too (WEB-106), and takes a wrong one off (WEB-107).

## Limits

- "Billed" is before GST and "received" is what came in, so the two do not subtract to what is owed; "Still owes" is the
  receivables page's own figure.
- An advance to a supplier that names no project is not counted on any project.
- "Drawings" are the current revisions; Mesiri does not know which are as-built.
- The page is part of Cost control, so a company without that module does not see it.

**Rollback.** Revert the commit; there is no migration and nothing is stored.
