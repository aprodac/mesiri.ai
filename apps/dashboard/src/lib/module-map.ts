import {
  AlertCircle,
  BarChart3,
  BookOpenCheck,
  Boxes,
  Calculator,
  CalendarDays,
  House,
  AlarmClock,
  CircleCheck,
  ClipboardCheck,
  ClipboardList,
  FileSearch,
  FileText,
  Gauge,
  HardHat,
  FolderOpen,
  Layers,
  MapPinned,
  PackageSearch,
  Handshake,
  Landmark,
  ReceiptText,
  ShoppingCart,
  Truck,
  Activity,
  CalendarRange,
  ListTodo,
  ListChecks,
  ShieldAlert,
  Rocket,
  Stamp,
  Settings as SettingsIcon,
  type LucideIcon,
} from 'lucide-react'
import type { ModuleKey } from './modules'

// The construction-ERP module map (WEB-72): every module and page a contractor's ERP has, that
// Mesiri builds now (V1) or next (V1.5). Studied 6 Nov 2026 from Powerplay, Onsite, Indian
// construction ERPs and Procore/Buildertrend; the full map, with Later and Not-planned pages,
// is the "Construction ERP Map" reference page. One list drives the preview sidebar, the
// placeholder routes, the top-bar breadcrumb and the placeholder pages, so a page is named
// once. When a planned page is built, change its `status` to 'built' and point `url` at it.

/** Mirrors backend EXPENSE_VIEW_ROLES: pages that show rates, margins or money owed. */
export const MONEY_ROLES = ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE', 'PROJECT_MANAGER'] as const
// NXT-01/02: client contracts and bills (D-N3 default; backend may_manage_money).
const BILLING_ROLES = ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] as const
const MANAGERS = ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'PROJECT_MANAGER'] as const

export type PageStatus = 'built' | 'planned'
export type Phase = 'V1' | 'V1.5' | 'Later'

/** One way a page works from WhatsApp. */
export interface WhatsAppExample {
  /** 'save': it goes on a card that waits for Save. 'answer': Mesiri answers in the chat. */
  kind: 'save' | 'answer'
  /** What someone sends Mesiri, in their words. */
  say: string
  /** An example of what comes back: the card's lines (one per line), or the answer. */
  reply: string
  /** The WhatsApp assistant's tools that do it (apps/whatsapp-assistant/src/agent_api/tools.py ALLOWED). */
  tools: string[]
}

export interface ModulePage {
  title: string
  /** Address, with ?view= for a view of a built page. Planned pages own their path. */
  url: string
  status: PageStatus
  phase: Phase
  /** What question the page answers, in one sentence (shown on the placeholder). */
  about: string
  /** The same, on a real site. */
  example: string
  /** How this page works from WhatsApp (UX-08, guided onboarding): what someone sends Mesiri and what comes back.
   *  Every built page has either this or `whatsappNone`; tests/agent_api/test_module_map_whatsapp.py checks that, and
   *  that each example's `tools` are real WhatsApp-assistant tools, so a page never promises what WhatsApp can't do. */
  whatsapp?: WhatsAppExample[]
  /** Why this page has no WhatsApp way in, in one line (it is set up or read here). */
  whatsappNone?: string
  /** Tracker IDs (docs/plans/V1_TRACKER.md). */
  tracker?: string
  /** Only these roles see it (the API refuses the rest). */
  roles?: readonly string[]
  /** A shorter name for the sidebar, when the title is long. */
  navTitle?: string
  /** Also listed in this module's menu, but its home is another module (breadcrumb, counts). */
  shortcut?: boolean
  /** Built pages that already hold part of this, linked from the placeholder. */
  related?: { title: string; url: string }[]
  /** Hidden when the company has this module switched off, when it differs from its group's (Accounts, ACC). */
  module?: ModuleKey
  /** SS-37: the version of this page's guide (default 1). Raise it when the page changes in a way its users would
   *  notice, and say what changed in `guideNew`: the page's strip shows once more as "Updated", and its help shows
   *  it under "What's new" (guided-onboarding-plan.md 6.7 rule 5). */
  guideVersion?: number
  /** SS-37: what changed at `guideVersion`, in one line ("Filter by vendor; export to Excel"). */
  guideNew?: string
}

export interface ModuleGroup {
  key: string
  title: string
  icon: LucideIcon
  /** Icon colour in the sidebar (see NAV_TONES there). */
  tone: 'orange' | 'sky' | 'rose' | 'emerald' | 'violet' | 'amber' | 'green' | 'teal' | 'indigo'
  /** What the module is for, in one line. */
  about: string
  /** Hidden when the company has this module switched off (WEB-02). */
  module?: ModuleKey
  /** Where the module sits in the project's story (UX-04, docs/plans/ui-story-plan.md section 4): the sidebar
   *  shows the daily pages, then PLAN, SITE, BUY, MONEY, then Settings. */
  section: NavSection
  /** Its pages are its section's rows, with no drawer (Tasks: a section of its own, Adarsh 9 Nov 2026). */
  flat?: boolean
  pages: ModulePage[]
}

/** The sidebar's sections, in the order of a project's life (UX-04). */
export type NavSection = 'daily' | 'tasks' | 'plan' | 'site' | 'buy' | 'money' | 'settings'

export const SECTION_TITLES: Record<NavSection, string> = {
  daily: 'Every day',
  tasks: 'Tasks',
  plan: 'Plan',
  site: 'Site',
  buy: 'Buy',
  money: 'Money',
  settings: 'Settings',
}

/** Each role's day comes first (UX-04/UX-11): the same sections, in the order the role reaches for them. */
export const SECTION_ORDER: Record<string, NavSection[]> = {
  // Tasks (who does what by when) comes first for everyone who gives or does them; finance neither gives nor does
  // one, so it comes last for them.
  ADMIN: ['tasks', 'plan', 'site', 'buy', 'money'],
  OWNER: ['tasks', 'plan', 'site', 'buy', 'money'],
  SUPER_ADMIN: ['tasks', 'plan', 'site', 'buy', 'money'],
  PROJECT_MANAGER: ['tasks', 'site', 'plan', 'buy', 'money'],
  SITE_ENGINEER: ['tasks', 'site', 'buy', 'plan', 'money'],
  FINANCE: ['money', 'buy', 'site', 'plan', 'tasks'],
}

export function sectionOrder(role: string | null | undefined): NavSection[] {
  return SECTION_ORDER[(role || '').toUpperCase()] ?? SECTION_ORDER.ADMIN
}

export const MODULE_GROUPS: ModuleGroup[] = [
  {
    key: 'site',
    title: 'Site',
    icon: CalendarDays,
    tone: 'orange',
    about: 'What happened on site today, and what is stuck.',
    section: 'daily',
    pages: [
      { title: 'Home', url: '/home', status: 'built', whatsapp: [{ kind: 'answer', say: "What is waiting for me?", reply: "5 waiting, 2 urgent: wages for 2–8 Nov at Main building to pay, 200 bags cement for Green Villa, Suresh's bill B-3 flagged.", tools: ['waiting'] }], phase: 'V1', about: 'What needs you this week and how your projects are doing, for your role.', example: 'Pay 2 suppliers, chase Mr. Thomas, Green Villa 4% over budget.', tracker: 'UX-61, UX-65, UX-68', related: [{ title: 'Today', url: '/today' }] },
      { title: 'Today', url: '/today', status: 'built', whatsapp: [{ kind: 'save', say: "6 masons, 4 helpers. First-floor slab shuttering done. Cement ran out.", reply: "Main building, today\n6 masons, 4 helpers\nSlab shuttering, first floor: done\nIssue: cement ran out", tools: ['record_attendance', 'record_work', 'report_issue'] }, { kind: 'answer', say: "What happened at the sites today?", reply: "Main building: 10 people, slab shuttering done, cement ran out. Compound wall hasn't reported yet.", tools: ['day_summary'] }], phase: 'V1', about: "Each site's day: what came in, what is missing, what needs you.", example: 'Main building sent 4 updates; Compound wall has not reported.' },
      { title: 'Daily reports', url: '/reports', status: 'built', whatsapp: [{ kind: 'save', say: "Send today's report", reply: "Today's report, Green Villa\nTo the owner and the client", tools: ['send_dpr'] }, { kind: 'save', say: "Rain today, no work at Compound wall", reply: "Compound wall, today\nRain: no work", tools: ['set_site_conditions'] }], phase: 'V1', about: 'Every DPR, newest first.', example: 'Last evening\'s PDF that went to the owner.' },
      { title: 'Weekly & monthly', url: '/reports/period', status: 'built', whatsapp: [{ kind: 'answer', say: "Send me October's report for Green Villa", reply: "October for Green Villa: work against plan, labour, materials and money. (PDF attached)", tools: ['period_report'] }, { kind: 'save', say: "Send the monthly report to Ravi on the 1st", reply: "Monthly report, Green Villa\nTo Ravi, every 1st", tools: ['schedule_report'] }], phase: 'V1', about: 'A week or a month in one report: work against plan, labour, materials, money and what needs you, as PDF and Excel.', example: 'October report to the MD on the 1st: 3 sites, ₹42 L spent, 2 delays.', tracker: 'PRC-19, PRC-20', related: [{ title: 'Daily reports', url: '/reports' }] },
      { title: 'Issues', url: '/issues', status: 'built', whatsapp: [{ kind: 'save', say: "No water since morning at Compound wall", reply: "Issue, Compound wall\nNo water since morning", tools: ['report_issue'] }, { kind: 'save', say: "Water is back at Compound wall", reply: "Close issue\nNo water since morning", tools: ['resolve_issue'] }], phase: 'V1', about: 'Hindrances reported from site, open until someone acts.', example: 'No water since morning; shuttering team didn\'t come.' },
      { title: 'Approvals', url: '/site/approvals', status: 'built', whatsapp: [{ kind: 'answer', say: "What is waiting for me?", reply: "5 waiting, 2 urgent: wages for 2–8 Nov at Main building to pay, 200 bags cement for Green Villa, Suresh's bill B-3 flagged.", tools: ['waiting'] }], phase: 'V1', about: 'Everything waiting on you in one place: requests, bills, wages, reports, counts, tasks.', example: 'Approve Suresh\'s bill, approve last week\'s wages, order 200 bags cement.', tracker: 'NXT-08, UX-62', related: [{ title: 'Requests', url: '/materials/requests' }, { title: 'Wages', url: '/labour/wages' }] },
      { title: 'Site log', url: '/site-log', status: 'built', whatsapp: [{ kind: 'save', say: "Plastering 120 sq ft on the second floor (with a photo)", reply: "Work, Main building\nPlastering, second floor: 120 sq ft\n1 photo", tools: ['record_work'] }, { kind: 'answer', say: "What was done yesterday at Main building?", reply: "Yesterday at Main building: plastering 120 sq ft on the second floor, 8 people, 50 bags cement used.", tools: ['timeline'] }], phase: 'V1', about: 'Everything the sites sent: work, photos, all entries.', example: '5 m³ poured on grid B, with photos.' },
      { title: 'Quality checks', url: '/site/quality', status: 'built', module: 'tasks', whatsappNone: "Checks and cube results are filled here, on a phone or a computer.", phase: 'V1.5', about: 'Checklists before key work, and concrete cube tests at 7 and 28 days.', example: 'Before the first-floor slab: 7 points, 1 not OK, put right, passed by Priya. Cubes M25: 27.4 at 28 days.', tracker: 'QC-01', related: [{ title: 'Snag list', url: '/site/snags' }] },
      { title: 'Safety', url: '/site/safety', status: 'planned', phase: 'Later', about: 'Incidents, near misses and toolbox talks, with photos.', example: 'Worker on the scaffold without a helmet: photo, who acted, by when.', related: [{ title: 'Issues', url: '/issues' }] },
      { title: 'Snag list', url: '/site/snags', status: 'built', module: 'tasks', whatsappNone: "Snags are added and closed here, with a photo.", phase: 'V1.5', about: 'Defects to fix before handover, room by room, until closed.', example: 'Bedroom 2: tile chipped near the door; closed with a photo after replacement.', tracker: 'QC-01', related: [{ title: 'Quality checks', url: '/site/quality' }] },
      { title: 'Analytics', url: '/analytics', status: 'built', whatsapp: [{ kind: 'answer', say: "How many people worked this week at Green Villa?", reply: "This week at Green Villa: 214 person-days, most on Thursday (38).", tools: ['labour_attendance'] }], phase: 'V1', about: 'Trends across days and sites.', example: 'Which site reports late most often.' },
    ],
  },
  {
    key: 'tasks',
    title: 'Tasks',
    icon: ListChecks,
    tone: 'amber',
    about: 'Who does what by when: given here, moved to done by the person it is for, late ones flagged.',
    // TSK-01/02 (9 Nov 2026): a module of its own, switched on per company like Cost control. Web only for now
    // (Adarsh, 9 Nov): no WhatsApp tools or reminders, so no `whatsapp` sentence on its pages. Its own sidebar
    // section, TASKS, with the pages as rows (Adarsh, 9 Nov: "own sidebar section").
    module: 'tasks',
    section: 'tasks',
    flat: true,
    pages: [
      { title: 'My tasks', url: '/tasks', status: 'built', whatsappNone: "Tasks are given, done and closed here on the dashboard.", phase: 'V1', about: 'What is given to you, late first, then by the day it is due.', example: 'T-14 Tie steel for grid B, due Thursday; T-9 blocked: no shuttering.', tracker: 'TSK-02' },
      { title: 'All tasks', url: '/tasks?view=all', status: 'built', whatsappNone: "Tasks are given, done and closed here on the dashboard.", phase: 'V1', about: 'Every open task on the projects you see, by person, site and due day.', example: '23 open at Villa Kakkanad: 4 late, 6 due this week.', tracker: 'TSK-02' },
      { title: 'Overdue', url: '/tasks?view=overdue', status: 'built', whatsappNone: "Tasks are given, done and closed here on the dashboard.", phase: 'V1', about: 'Tasks past their day and still not done, with who has them.', example: 'T-6 Arun, 3 days late: waterproofing the terrace.', tracker: 'TSK-02' },
      { title: 'Done', url: '/tasks?view=done', status: 'built', whatsappNone: "Tasks are given, done and closed here on the dashboard.", phase: 'V1', about: 'What was finished and who closed it.', example: 'T-11 done by Biju yesterday.', tracker: 'TSK-02' },
      { title: 'Checklists', url: '/tasks/checklists', status: 'planned', phase: 'Later', about: 'Ready-made checklists to attach to a task before key work.', example: 'Before the slab pour: cover blocks, shuttering level, curing plan.', tracker: 'TSK-09', related: [{ title: 'Quality checks', url: '/site/quality' }] },
    ],
  },
  {
    key: 'planning',
    title: 'Planning',
    icon: ClipboardList,
    tone: 'teal',
    about: 'What the project should contain and cost, before work starts.',
    section: 'plan',
    pages: [
      { title: 'Project start', url: '/planning/setup', status: 'built', whatsapp: [{ kind: 'save', say: "New project Lake View for Mr Thomas at Kakkanad, starts 1 Dec", reply: "New project: Lake View\nClient: Mr Thomas, Kakkanad\nStarts 1 Dec", tools: ['create_project'] }], phase: 'V1', about: 'From "we won it" to "work starts": stage, contract dates, the BOQ from your Excel, the schedule, the site team, suppliers.', example: 'Upload the estimate sheet; 214 BOQ lines and a first schedule in 20 minutes.', tracker: 'ST-01, ST-03, ST-05', roles: MANAGERS, related: [{ title: 'Items', url: '/materials?view=items' }] },
      { title: 'Schedule', url: '/planning/schedule', status: 'built', whatsapp: [{ kind: 'answer', say: "What's late on Green Villa's schedule?", reply: "2 activities are late: first-floor slab (4 days), ground-floor brickwork (2 days). The slab pushes plastering.", tools: ['schedule'] }, { kind: 'save', say: "Move slab casting to 20 Nov", reply: "Schedule, Green Villa\nFirst-floor slab casting: 20 Nov", tools: ['update_schedule_activity'] }], phase: 'V1', about: 'The project timeline: what should happen when, what site has done, what is late and what it pushes.', example: 'Excavation 3 days late at 60%: footings and slab move; forecast handover 27 Nov.', tracker: 'ST-04' },
      { title: 'BOQ & budget', url: '/boq', status: 'built', whatsapp: [{ kind: 'save', say: "400 sq ft plastering done at Green Villa", reply: "Work, Green Villa\nPlastering: 400 sq ft", tools: ['record_work'] }, { kind: 'answer', say: "How much plastering is left on Green Villa's BOQ?", reply: "Internal plaster: 2,600 of 4,000 sq ft done, 1,400 left. Earned ₹3.1 L of its ₹4.8 L budget.", tools: ['budget_vs_actual'] }], phase: 'V1', about: 'Every work item with its quantity, client rate and budget rate.', example: 'Plastering 18,000 sq ft at ₹42; budget ₹36 per sq ft.', tracker: 'CC-02', roles: MONEY_ROLES },
      { title: 'Material plan', url: '/planning/materials', status: 'built', whatsapp: [{ kind: 'answer', say: "What do I need to order for next week at Green Villa?", reply: "For next week: 120 bags cement (40 in stock, none ordered), 2 loads M-sand. Cement runs short from Tuesday.", tools: ['material_plan'] }], phase: 'V1', about: 'What each material is needed for, week by week, from the BOQ and the schedule, against stock and orders; red from the week it runs short.', example: 'First floor slab on 20 Nov needs 380 bags cement; 150 in stock: short from the week of 17 Nov.', tracker: 'MP-01, MP-02', roles: MONEY_ROLES, related: [{ title: 'BOQ & budget', url: '/boq' }, { title: 'Stock', url: '/materials' }] },
      { title: 'Rate library', url: '/planning/rates', status: 'planned', phase: 'V1', about: "Standard output and material per unit of work, so a BOQ can be priced without a consultant.", example: 'Plastering 12 mm: 1 mason + 1 helper ≈ 80 sq ft a day. 1 m³ M20 ≈ 8 bags cement.', tracker: 'MP-01 (per BOQ line, built)', roles: MANAGERS, related: [{ title: 'BOQ & budget', url: '/boq' }, { title: 'Material plan', url: '/planning/materials' }] },
      { title: 'Live plans', url: '/planning/live', status: 'built', whatsapp: [{ kind: 'save', say: "Brickwork done in Bedroom 2, first floor", reply: "Work, Main building\nBrickwork, first floor, Bedroom 2: done", tools: ['record_work'] }], phase: 'V1', about: 'The drawings as live maps: every room and footing coloured by the work site sent on WhatsApp, per trade, with photos and a live feed.', example: 'First floor: Pantry plastering done (green), Office-1 under way; B3 footing concreted this morning.', tracker: 'DR-10, DR-11', related: [{ title: 'Documents', url: '/planning/documents' }, { title: 'Places', url: '/planning/places' }] },
      { title: 'Places', url: '/planning/places', status: 'built', whatsapp: [{ kind: 'answer', say: "What's left on the first floor?", reply: "First floor: plastering left in 3 of 5 rooms; flooring not started.", tools: ['place_progress'] }], phase: 'V1', about: 'Every floor and room coloured by the work site reported there, with the photos of each room; "what\'s left on the first floor?" on WhatsApp.', example: 'First floor: plastering done in all 5 rooms; tiling left in Room-2 and the kitchen.', tracker: 'LP-01..LP-05', related: [{ title: 'Schedule', url: '/planning/schedule' }] },
      { title: 'Drawing check', url: '/planning/drawing-check', status: 'built', whatsapp: [{ kind: 'answer', say: "What levels does S-101 show?", reply: "S-101: plinth +0.45, first floor +3.60, roof +6.75.", tools: ['drawing_facts'] }], phase: 'V1', about: 'Drop the architect\'s PDF: its sheets, levels, room sizes and fixtures, and what to ask the architect before it reaches site.', example: 'ROOM-1 is drawn 1740 x 590 cm (1,105 sq ft) but labelled 1,217 sq ft: the label looks copied from ROOM-2.', tracker: 'DR-01..DR-04', roles: MONEY_ROLES },
      { title: 'Drawings', url: '/planning/drawings', status: 'planned', phase: 'V1.5', about: 'Marking up drawings and linking their elements to progress. The register of drawings and their revisions is in Documents.', example: 'Column C4 on S-101 marked poured on 12 Nov.', tracker: 'DRW', related: [{ title: 'Documents', url: '/planning/documents' }] },
      { title: 'Documents', url: '/planning/documents', status: 'built', whatsapp: [{ kind: 'answer', say: "Send me the latest S-101", reply: "S-101, revision C (12 Nov). (PDF attached)", tools: ['find_documents'] }], phase: 'V1', about: 'Drawings with their revision, permits with their expiry, the contract and estimate (office only), per project; "send me the latest S-101" on WhatsApp.', example: 'S-101 rev C uploaded: rev B marked out of date. Building permit expires 3 Dec.', tracker: 'DOC-01, DR-07', related: [{ title: 'Drawing check', url: '/planning/drawing-check' }] },
      { title: 'Tendering', url: '/planning/tendering', status: 'planned', phase: 'Later', about: 'Price a new job from its BOQ and your rate library, to bid.', example: 'School building tender: 380 lines priced, 12% margin, bid ₹3.8 cr.', roles: MONEY_ROLES },
    ],
  },
  {
    key: 'cost',
    title: 'Cost control',
    icon: Gauge,
    tone: 'rose',
    about: 'Was the money spent matched by the work done? Green or red, every day.',
    // CC-01 (8 Nov 2026): a module of its own, switched on per company like Equipment.
    module: 'cost',
    section: 'money',
    pages: [
      { title: 'Overview', url: '/cost', status: 'built', whatsapp: [{ kind: 'answer', say: "How is Green Villa doing on cost?", reply: "Green Villa: 62% of the budget spent for 55% of the work. Labour is over by ₹1.2 L on brickwork.", tools: ['cost_today'] }], phase: 'V1', about: 'Every project with a BOQ, worst first: budget, done against spent, committed, the forecast at completion, the last 7 days, and the work lines over their labour budget (told once on WhatsApp too).', example: 'Villa Kakkanad: ₹4,500 under at completion; Block C: 2 red lines this week.', tracker: 'CC-19, CC-22, CC-23', roles: MONEY_ROLES },
      { title: 'BOQ & budget', url: '/boq', status: 'built', whatsapp: [{ kind: 'save', say: "400 sq ft plastering done at Green Villa", reply: "Work, Green Villa\nPlastering: 400 sq ft", tools: ['record_work'] }, { kind: 'answer', say: "How much plastering is left on Green Villa's BOQ?", reply: "Internal plaster: 2,600 of 4,000 sq ft done, 1,400 left. Earned ₹3.1 L of its ₹4.8 L budget.", tools: ['budget_vs_actual'] }], phase: 'V1', shortcut: true, about: 'Every work item with its quantity, client rate and budget rate, the work done on it and the budget it earned.', example: 'Plastering 18,000 sq ft at ₹42; budget ₹36 per sq ft.', tracker: 'CC-02, CC-04', roles: MONEY_ROLES },
      { title: 'Green / red', url: '/cost/green-red', status: 'built', whatsapp: [{ kind: 'answer', say: "Which work is over on labour this week?", reply: "Red: ground-floor brickwork, 18% over. Amber: plastering, 6% over.", tools: ['cost_today'] }], phase: 'V1', about: "Each BOQ line's labour against the labour budget its work earned, per day or period: green, amber or red, worst first, with why.", example: 'Plastering amber: ₹4,400 of labour for 300 sq ft, ₹14.67 per sq ft against ₹14.', tracker: 'CC-07', roles: [...MONEY_ROLES, 'SITE_ENGINEER'], related: [{ title: 'BOQ & budget', url: '/boq' }, { title: 'Attendance', url: '/labour' }] },
      { title: 'Budget vs actual', url: '/cost/budget', status: 'built', whatsapp: [{ kind: 'answer', say: "Budget against spent for Green Villa?", reply: "Budget ₹1.8 Cr. Earned by the work done: ₹96 L. Spent: ₹1.02 Cr.", tools: ['budget_vs_actual'] }, { kind: 'save', say: "Put today's 6 masons on ground-floor brickwork", reply: "Labour on BOQ line\nBrickwork, ground floor: 6 masons, today", tools: ['put_labour_on_boq'] }], phase: 'V1', about: 'For a project: the budget, the budget earned by the work done, and the money spent, for labour, materials and subcontract; per BOQ line the labour put on it against the labour it earned.', example: 'Plastering: ₹8,680 of labour earned, ₹4,400 spent, ₹4,280 under.', tracker: 'CC-04, CC-05', roles: MONEY_ROLES, related: [{ title: 'BOQ & budget', url: '/boq' }] },
      { title: 'Materials vs BOQ', url: '/cost/materials', status: 'built', whatsapp: [{ kind: 'answer', say: "Is cement use above the BOQ?", reply: "Cement: the work done needed 410 bags; 455 were used (11% over).", tools: ['materials_vs_boq'] }], phase: 'V1', about: 'Per material: what the work done needed by the BOQ norms against what was used, and what is short to finish beyond stock and open orders.', example: 'Cement: 4 bags used, the work needed 3; 26 bags short to finish.', tracker: 'CC-08', roles: MONEY_ROLES, related: [{ title: 'Material plan', url: '/planning/materials' }] },
      { title: 'Cost centres', url: '/cost/centres', status: 'built', whatsapp: [{ kind: 'answer', say: "What did we spend on diesel this month?", reply: "Fuel this month: ₹38,400 across 9 bills.", tools: ['list_expenses'] }], phase: 'V1', about: 'Where the money went: materials, labour, subcontract, fuel, equipment.', example: 'This month: materials ₹8.2 L, labour ₹3.1 L, fuel ₹18,000.', tracker: 'CC-01', roles: MONEY_ROLES, related: [{ title: 'Expenses', url: '/finance/expenses' }] },
      { title: 'Closeout report', url: '/cost/closeout', status: 'built', whatsapp: [{ kind: 'answer', say: "What is left before we close Green Villa?", reply: "5 things are open: 3 snags, 1 cube result, stock worth ₹82,000, 2 suppliers owed ₹1.4 L, and ₹2.1 L retention.", tools: ['closeout_report'] }], phase: 'V1.5', about: "A project at its end: what is still open, budget against spent, leftover stock, what is owed both ways, and the client's handover pack.", example: 'Villa Kakkanad: ₹2.4 Cr budget, ₹2.31 Cr spent, 3 suppliers unpaid.', tracker: 'CC-14, DOC-07', roles: MONEY_ROLES, related: [{ title: 'Project documents', url: '/planning/documents' }, { title: 'Quality checks', url: '/site/quality' }] },
    ],
  },
  {
    key: 'materials',
    title: 'Materials',
    icon: Boxes,
    tone: 'emerald',
    module: 'materials',
    about: 'What is on site, what came, what went into the work.',
    section: 'site',
    pages: [
      { title: 'Stock', url: '/materials?view=stock', status: 'built', whatsapp: [{ kind: 'answer', say: "How much cement is left at Green Villa?", reply: "Green Villa has 92 bags of cement.", tools: ['stock_levels'] }, { kind: 'save', say: "Set minimum cement at Villa 100 bags", reply: "Minimum stock, Green Villa\nCement: 100 bags", tools: ['set_minimum_stock'] }], phase: 'V1', about: 'What is on site now, how long it lasts, what is coming on orders and what the sites asked for; a minimum per item, and a morning note with a draft request when a site goes below it.', example: 'Cement: 40 bags at Villa, below the minimum of 100; order 200.', tracker: 'WEB-77, PRC-47' },
      { title: 'Movements', url: '/materials?view=movements', status: 'built', whatsapp: [{ kind: 'save', say: "200 bags cement came from Malabar", reply: "Received, Main building\nCement: 200 bags, from Malabar", tools: ['record_receipt'] }, { kind: 'save', say: "Used 20 bags cement for the slab today", reply: "Used, Main building\nCement: 20 bags, slab", tools: ['record_usage'] }], phase: 'V1', about: 'The register: every delivery, use and move.', example: '+100 bags cement from Malabar Hardware, ₹41,400.' },
      { title: 'Items', url: '/materials?view=items', status: 'built', whatsapp: [{ kind: 'save', say: "Add material: 2-way switch 6A", reply: "New material\n2-way switch 6A (nos)", tools: ['add_material'] }], phase: 'V1', about: 'Your list of materials, with category and unit.', example: 'Cement OPC 53 · Structural › Concrete · bags.', roles: MANAGERS },
      { title: 'Requests', url: '/materials/requests', status: 'built', whatsapp: [{ kind: 'save', say: "Need 200 bags cement by Friday for the first-floor slab", reply: "Request, Main building\nCement: 200 bags, by Friday", tools: ['ask_for_material'] }, { kind: 'answer', say: "Show my requests", reply: "Your open requests: REQ-0012 cement 200 bags (by Fri), REQ-0013 TMT 12mm 40 bars.", tools: ['my_requests'] }], phase: 'V1', shortcut: true, about: 'What the site asks for, before anyone orders it.', example: 'Engineer: need 200 bags cement by Friday for the first-floor slab.', tracker: 'PRC-22', related: [{ title: 'Stock', url: '/materials' }] },
      { title: 'Stock count', url: '/materials/counts', status: 'built', whatsapp: [{ kind: 'save', say: "Count: cement 92 bags, sand 3 loads", reply: "Stock count, Main building\nCement: 92 bags\nM-sand: 3 loads", tools: ['start_stock_count', 'count_stock'] }], phase: 'V1', about: 'Count a site on a phone; book against counted, the differences in units and rupees; the owner approves them into the book. Sites not counted in 30 days are flagged.', example: 'SC-0004 Villa: cement 8 bags short (₹3,200, wastage), steel 100 kg more.', tracker: 'PRC-48', related: [{ title: 'Stock', url: '/materials' }] },
      { title: 'Stock value', url: '/materials/value', status: 'built', whatsapp: [{ kind: 'answer', say: "What is the stock at Green Villa worth?", reply: "Stock at Green Villa: ₹4.6 L. Steel ₹2.1 L, cement ₹1.2 L.", tools: ['stock_summary'] }], phase: 'V1', about: 'What the stock on site is worth (quantity x average rate), by category, the top items, and what has not moved in 30 days.', example: 'Villa: ₹4.2 L in stock; ₹38,000 of tiles not used in 30 days.', tracker: 'PRC-49', roles: MONEY_ROLES, related: [{ title: 'Stock', url: '/materials' }] },
      { title: 'Central store', url: '/materials/store', status: 'planned', phase: 'Later', about: 'A yard or godown that buys in bulk and sends to sites.', example: '20 tonnes of steel at the yard; 3 tonnes sent to the villa today.', related: [{ title: 'Movements', url: '/materials?view=movements' }] },
    ],
  },
  {
    key: 'procurement',
    title: 'Procurement',
    icon: ShoppingCart,
    tone: 'sky',
    about: 'From "the site needs it" to "the supplier is paid", each step checked against the last.',
    section: 'buy',
    pages: [
      // PRC-31: requests and orders are one flow; Requests also sits here (the same page as Materials > Requests).
      { title: 'Requests', url: '/materials/requests', status: 'built', whatsapp: [{ kind: 'save', say: "Need 200 bags cement by Friday for the first-floor slab", reply: "Request, Main building\nCement: 200 bags, by Friday", tools: ['ask_for_material'] }, { kind: 'answer', say: "Show my requests", reply: "Your open requests: REQ-0012 cement 200 bags (by Fri), REQ-0013 TMT 12mm 40 bars.", tools: ['my_requests'] }], phase: 'V1', about: 'What the sites ask for, before anyone orders it.', example: 'Engineer: need 200 bags cement by Friday for the first-floor slab.', tracker: 'PRC-22' },
      { title: 'Purchase orders', url: '/procurement/orders', status: 'built', whatsapp: [{ kind: 'save', say: "Order 200 bags cement from Malabar at ₹400", reply: "Order to Malabar\nCement: 200 bags at ₹400", tools: ['place_order'] }], phase: 'V1', about: 'Orders to suppliers, with what is still to arrive and duplicate warnings.', example: 'PO-0042 to Malabar: 200 bags at ₹400, 150 delivered, 50 pending.', tracker: 'PRC-06..10', related: [{ title: 'Movements', url: '/materials?view=movements' }] },
      { title: 'Goods received (GRN)', navTitle: 'GRN', url: '/procurement/grn', status: 'built', phase: 'V1', about: 'Each delivery received against its order: GRN number, challan photo, quantity accepted and rejected, who received it.', example: 'GRN-0117: 150 of 200 bags against PO-0042, 3 torn bags rejected, challan photo attached, received by Arun.', whatsapp: [{ kind: 'save', say: "150 bags cement came against PO-0042, 3 torn", reply: "Received against PO-0042\nCement: 150 bags\n3 torn bags not accepted", tools: ['record_receipt'] }], tracker: 'PRC-08', related: [{ title: 'Deliveries today (Movements)', url: '/materials?view=movements' }] },
      { title: 'Pending deliveries', url: '/procurement/pending', status: 'built', whatsapp: [{ kind: 'answer', say: "What hasn't arrived yet?", reply: "2 orders waiting: Malabar cement 200 bags (due yesterday), KSL steel 40 bars (due Friday).", tools: ['purchase_orders'] }], phase: 'V1', about: 'What is ordered but has not arrived, by date or by supplier, with one message to chase each shop.', example: '3 orders past their date: 50 bags cement from Malabar, 2 days late.', tracker: 'PRC-45', related: [{ title: 'Purchase orders', url: '/procurement/orders' }] },
      { title: 'Bills', url: '/procurement/bills', status: 'planned', phase: 'V1', about: 'Supplier bills matched to deliveries; material delivered but not billed.', example: 'Bill says 200 bags at ₹420, delivery says 150 at ₹400: flagged.', tracker: 'PRC-11', roles: MONEY_ROLES },
      { title: 'Rates', url: '/procurement/rates', status: 'built', whatsapp: [{ kind: 'answer', say: "What did we pay for cement last time?", reply: "Last orders for cement: ₹395 a bag from Malabar (8 Nov), ₹402 from KK (2 Nov).", tools: ['purchase_orders'] }], phase: 'V1', about: 'What each item cost, from which supplier, over time.', example: 'Cement ₹14 more than last time at Malabar.', tracker: 'PRC-14, PRC-16', roles: MONEY_ROLES },
      { title: 'Quotations', url: '/procurement/quotations', status: 'built', whatsapp: [{ kind: 'save', say: "Get quotes from Malabar, KK and Sree for 500 bags cement", reply: "Ask for quotes: cement, 500 bags\nFrom Malabar, KK, Sree", tools: ['ask_for_quotes'] }, { kind: 'save', say: "KK quoted 398 for cement", reply: "Quote from KK\nCement: ₹398 a bag", tools: ['record_quote'] }], phase: 'V1', about: 'Ask several suppliers, compare side by side as each really costs you (GST and all), and order the chosen ones.', example: 'Three shops quote for TMT 12 mm: KK cheapest at ₹60/kg, saves ₹8,000.', tracker: 'PRC-40..44', roles: MONEY_ROLES, related: [{ title: 'Rates', url: '/procurement/rates' }, { title: 'Purchase orders', url: '/procurement/orders' }] },
      { title: 'Suppliers', url: '/finance/vendors', status: 'built', whatsapp: [{ kind: 'answer', say: "How much do we owe Malabar?", reply: "You owe Malabar ₹1,84,000: 3 bills, the oldest 34 days.", tools: ['supplier_payables', 'supplier_account'] }, { kind: 'save', say: "Paid Malabar 50,000 by UPI", reply: "Payment to Malabar\n₹50,000, UPI", tools: ['pay_supplier'] }], phase: 'V1', about: 'Suppliers with phone, GSTIN and credit days, and what you owe each one.', example: 'Malabar Hardware · ₹26,000 due, ₹10,000 overdue' },
      { title: 'Reports', url: '/procurement/reports', status: 'planned', phase: 'V1', about: 'Spend by supplier, category and project; late deliveries; rate changes.', example: 'October: ₹28 L bought, 41% from Malabar; 6 late deliveries; cement up 3.5%.', tracker: 'PRC-19', roles: MONEY_ROLES, related: [{ title: 'Movements', url: '/materials?view=movements' }] },
      { title: 'Returns', url: '/procurement/returns', status: 'built', whatsapp: [{ kind: 'save', say: "12 steel bars bent, returning to KSL", reply: "Return to KSL\nTMT steel: 12 bars, bent", tools: ['return_to_supplier'] }], phase: 'V1', about: 'Material sent back to the supplier from a GRN, a delivery or their page; the debit note lowers what you owe them at once, until a replacement or credit settles it.', example: 'Bent steel returned: DN-0003, Kerala Steels owes ₹8,400 back.', tracker: 'PRC-46', roles: MONEY_ROLES, related: [{ title: 'Goods received (GRN)', url: '/procurement/grn' }, { title: 'Suppliers', url: '/finance/vendors' }] },
      { title: 'Rate contracts', url: '/procurement/contracts', status: 'planned', phase: 'Later', about: 'Yearly agreed rates with a supplier, used on every order automatically.', example: 'Malabar: cement at ₹395 a bag until March.', roles: MONEY_ROLES },
    ],
  },
  {
    key: 'labour',
    title: 'Labour',
    icon: HardHat,
    tone: 'amber',
    module: 'labour',
    about: 'Who worked, what it cost, and whether the work matched the cost.',
    section: 'site',
    pages: [
      { title: 'Attendance', url: '/labour', status: 'built', whatsapp: [{ kind: 'save', say: "Suresh team: 4 masons, 2 helpers today", reply: "Attendance, Main building\nSuresh team: 4 masons, 2 helpers", tools: ['record_attendance'] }], phase: 'V1', about: 'Who worked today, by contractor and trade.', example: '4 masons and 2 helpers under Suresh.' },
      { title: 'Muster roll', url: '/labour?view=muster', status: 'built', whatsapp: [{ kind: 'answer', say: "Who was absent today at Main building?", reply: "Absent today: Ravi, Manoj. 14 present.", tools: ['labour_attendance'] }], phase: 'V1', about: "A site's month as the grid sites keep: each person down, each day across, P / ½ / A, overtime, totals; from attendance, never typed again. Export for the contractor or the labour office.", example: 'November at Compound wall: 14 people, 312 man-days, 18 h overtime.', tracker: 'LW-02' },
      { title: 'Workers', url: '/labour?view=workers', status: 'built', whatsapp: [{ kind: 'answer', say: "What is Ravi's daily wage?", reply: "Ravi, mason: ₹1,000 a day.", tools: ['list_workers'] }], phase: 'V1', about: 'Your workers and their daily wage.', example: 'Mason ₹1,200 a day, helper ₹800.' },
      { title: 'Teams', url: '/labour?view=teams', status: 'built', whatsapp: [{ kind: 'answer', say: "How many days did Suresh's team do this week?", reply: "Suresh team this week: 31 person-days (4 masons, 2 helpers).", tools: ['labour_teams', 'labour_attendance'] }], phase: 'V1', about: "Labour contractors and their teams: who is in each, how many days they did; a team is paid through its contractor and has its own account.", example: "Suresh team: 12 on the register, 260 man-days in 30 days.", tracker: 'LW-01', related: [{ title: 'Suppliers', url: '/finance/vendors' }] },
      { title: 'Productivity', url: '/labour/productivity', status: 'planned', phase: 'V1', about: 'Labour cost against measured output and the benchmark. Labour is put on BOQ lines in Cost control > Budget vs actual (CC-05); this page is the colour per line (CC-07).', example: '₹6,400 of labour, 180 sq ft plastered, benchmark 160: green.', tracker: 'CC-05, CC-07', roles: MONEY_ROLES, related: [{ title: 'Attendance', url: '/labour' }] },
      { title: 'Wages', url: '/labour/wages', status: 'built', whatsapp: [{ kind: 'answer', say: "What do I pay Suresh's team this week?", reply: "Suresh team this week: ₹38,600 for 31 days, less ₹2,000 advance: ₹36,600.", tools: ['wage_sheet'] }, { kind: 'save', say: "Approve this week's wages", reply: "Approve wage sheet, week of 9 Nov\n₹1,12,400", tools: ['approve_wage_sheet'] }], phase: 'V1', about: "A site's pay week: each worker and team, days from attendance × wage, overtime, the advance taken back and deductions, to pay; approve, pay from cash or bank, send the slip.", example: "Suresh team, 2–8 Nov: 48 man-days, ₹38,400, advance ₹5,000 back, ₹33,400 paid from site cash.", tracker: 'LW-04, LW-05', roles: MONEY_ROLES, related: [{ title: 'Advances', url: '/labour/advances' }, { title: 'Cash & bank book', url: '/accounts/cash-bank' }] },
      { title: 'Advances', url: '/labour/advances', status: 'built', whatsapp: [{ kind: 'save', say: "Gave Ravi 500 advance", reply: "Advance to Ravi\n₹500, cash", tools: ['give_labour_advance'] }], phase: 'V1', about: 'Money given to a worker or a labour team before payday, from a money account; taken back off their next wages on its own.', example: 'Ravi ₹500 on Tuesday from site petty cash; ₹500 back on Saturday.', tracker: 'LW-03', related: [{ title: 'Wages', url: '/labour/wages' }] },
      { title: 'Labour reports', url: '/labour/reports', status: 'built', whatsapp: [{ kind: 'answer', say: "How much did we pay Rahim's team this month?", reply: "Rahim's team, 1–21 Nov: 129 man-days, ₹90,300 earned, ₹60,200 paid, ₹30,100 still to pay.", tools: ['labour_report', 'labour_statement'] }], phase: 'V1', about: 'Labour for a period by who is paid, site, project or trade: days, wages earned, paid and owed; each worker\'s or team\'s statement, shared on WhatsApp.', example: 'Last 4 weeks by site: Main block 170 man-days, ₹1,52,000 earned, ₹1,40,000 paid, ₹12,000 owed.', tracker: 'LW-10', roles: MONEY_ROLES, related: [{ title: 'Wages', url: '/labour/wages' }, { title: 'Advances', url: '/labour/advances' }] },
      { title: 'Site engineers', url: '/labour/on-duty', status: 'built', whatsappNone: "Engineers check in from the mobile app; the admin gets one WhatsApp message in the evening when something needs a look.", phase: 'V1.5', about: 'When site engineers were at the site and when they were away, between check-in and check-out in the app.', example: 'Anu, Annex: in 8:52, at site 5 h 13 min of 8 h 38 min; away 3 h 25 min, "Cement supplier".', tracker: 'MOB-26', roles: ['ADMIN', 'OWNER', 'PROJECT_MANAGER'], related: [{ title: 'Attendance', url: '/labour' }] },
    ],
  },
  {
    key: 'subcontract',
    title: 'Subcontract',
    icon: Handshake,
    tone: 'violet',
    about: 'Work given out at an agreed rate, paid against measured quantity.',
    section: 'buy',
    pages: [
      { title: 'Subcontractors', url: '/subcontract/teams', status: 'built', whatsapp: [{ kind: 'answer', say: "What do we owe the tiling team?", reply: "Tiling team: ₹42,000 owed on bill 3; ₹10,000 advance still to recover.", tools: ['subcontractor_statement'] }], phase: 'V1', tracker: 'NXT-05..07', about: 'Every outside team, what they work on, and what you owe each.', example: "Ravi's plastering team: 2 sites, ₹46,000 due, ₹10,000 advance.", roles: MONEY_ROLES },
      { title: 'Work orders', url: '/subcontract/work-orders', status: 'built', whatsapp: [{ kind: 'save', say: "Work order to Sree tiles: floor tiling 2,400 sq ft at ₹38", reply: "Work order to Sree tiles\nFloor tiling: 2,400 sq ft at ₹38", tools: ['create_work_order'] }, { kind: 'save', say: "Sree tiles did 600 sq ft this week", reply: "Measured, Sree tiles\nFloor tiling: 600 sq ft", tools: ['measure_work'] }], phase: 'V1', tracker: 'NXT-05', about: 'Who does which work at what rate.', example: "Plastering to Ravi's team at ₹14 per sq ft, 18,000 sq ft." },
      { title: 'Bills & checks', url: '/subcontract/bills', status: 'built', whatsapp: [{ kind: 'save', say: "Concrete team bill ₹15,000 for 2.4 m³", reply: "Bill, concrete team\n2.4 m³: ₹15,000", tools: ['record_subcontract_bill'] }], phase: 'V1', about: 'Each payment checked against the quantity measured.', example: '₹15,000 to the concrete team: 2.4 m³ × ₹6,000 = ₹14,400, slight overpay.', tracker: 'CC-06', roles: MONEY_ROLES },
    ],
  },
  {
    key: 'finance',
    title: 'Finance',
    icon: Landmark,
    tone: 'violet',
    module: 'finance',
    about: "Money in and out of the company's accounts.",
    section: 'money',
    pages: [
      { title: 'Expenses', url: '/finance/expenses', status: 'built', whatsapp: [{ kind: 'save', say: "Paid ₹3,800 diesel for the generator (with the bill photo)", reply: "Expense, Main building\nDiesel, generator: ₹3,800\nBill photo", tools: ['record_expense'] }], phase: 'V1', about: 'Every expense with its photo and who paid.', example: '₹100 petrol from the engineer\'s petty cash.', roles: MONEY_ROLES },
      { title: 'Money', url: '/finance/money', status: 'built', whatsapp: [{ kind: 'answer', say: "How much is in the site cash box?", reply: "Site cash, Main building: ₹12,450.", tools: ['money_accounts'] }], phase: 'V1', about: 'Accounts and petty cash balances.', example: 'Site petty cash ₹4,200; office bank.' },
      { title: 'Suppliers', url: '/finance/vendors', status: 'built', whatsapp: [{ kind: 'answer', say: "How much do we owe Malabar?", reply: "You owe Malabar ₹1,84,000: 3 bills, the oldest 34 days.", tools: ['supplier_payables', 'supplier_account'] }, { kind: 'save', say: "Paid Malabar 50,000 by UPI", reply: "Payment to Malabar\n₹50,000, UPI", tools: ['pay_supplier'] }], phase: 'V1', shortcut: true, about: 'Suppliers, subcontractors, hire and services, and what you owe each: bills, deliveries not billed, payments, advances, balance.', example: 'Malabar: ₹40,000 + ₹36,000 delivered − ₹50,000 paid = ₹26,000 due.', tracker: 'CC-09, CC-10' },
      { title: 'Settings', url: '/finance/settings', status: 'built', whatsapp: [{ kind: 'save', say: "Add expense category Scaffolding hire", reply: "New expense category\nScaffolding hire", tools: ['add_expense_category'] }], phase: 'V1', about: 'Categories and finance options.', example: 'Expense categories.' },
    ],
  },
  {
    key: 'accounts',
    title: 'Accounts',
    icon: BookOpenCheck,
    tone: 'indigo',
    module: 'finance',
    about: "The company's books: every rupee in and out, by party and by project, ready for the CA and Tally.",
    section: 'money',
    pages: [
      { title: 'Accounts home', navTitle: 'Home', url: '/accounts', status: 'built', whatsapp: [{ kind: 'answer', say: 'How much money do we have?', reply: 'Cash and bank ₹15.9 L. Clients owe ₹6.4 L, you owe ₹2.1 L.', tools: ['money_today'] }], phase: 'V1', module: 'accounts', about: "The owner's one screen: cash and bank today, owed to us and by us, this month's profit against last, the year by month, GST this month, TDS to deposit, the projects best first.", example: 'Cash ₹15.9 L; clients owe ₹6.4 L; profit this month ₹2.1 L, up 18%.', tracker: 'ACC-09', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Project P&L', url: '/accounts/projects', status: 'built', whatsappNone: "The books are kept by themselves from what is recorded on WhatsApp and here; read them on this page.", phase: 'V1', module: 'accounts', about: 'Profit or loss of each project: billed to the client minus every cost booked to it, its position (received, owed, retention held), against the BOQ budget.', example: 'Villa Kakkanad: ₹62 L billed, ₹54.8 L cost, ₹7.2 L profit (11.6%).', tracker: 'ACC-08, CC-20', roles: MONEY_ROLES, related: [{ title: 'BOQ & budget', url: '/boq' }] },
      { title: 'Ledgers', url: '/accounts/ledgers', status: 'built', whatsappNone: "The books are kept by themselves from what is recorded on WhatsApp and here; read them on this page.", phase: 'V1', module: 'accounts', about: 'Every ledger in the books with its balance: suppliers, clients, bank and cash, expense heads; each with every entry and a running balance.', example: "Malabar: bill ₹11,800, paid ₹5,000 and ₹2,000 on account → ₹4,800 Cr.", tracker: 'ACC-05', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'], related: [{ title: 'Suppliers', url: '/finance/vendors' }] },
      { title: 'Receivables', url: '/accounts/receivables', status: 'built', whatsapp: [{ kind: 'save', say: "Client paid 5 lakh for RA-03", reply: "Received from the client\n₹5,00,000 against RA-03", tools: ['record_client_receipt'] }, { kind: 'answer', say: "What does the client still owe on Green Villa?", reply: "Green Villa: ₹7.2 L due, RA-03 is 21 days old.", tools: ['receivables'] }, { kind: 'answer', say: "When do we get the retention back?", reply: "₹4.1 L held on Green Villa, due 15 Jan.", tools: ['retention_held'] }, { kind: 'answer', say: "How much work have we not billed?", reply: "₹6.4 L of work done is not billed.\nGreen Villa ₹4.8 L · Lake View ₹1.6 L (RA-02 in draft)", tools: ['work_not_billed'] }], phase: 'V1', about: 'What each client owes, most first, by age; work done and not billed yet; retention held and when it is due; money received against a bill, on account, as an advance or as retention.', example: 'Mr. Thomas: RA-02 ₹2.67 L left, 38 days; ₹8.5 L advance recovered through the bills.', tracker: 'NXT-03', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Cash & bank book', url: '/accounts/cash-bank', status: 'built', whatsapp: [{ kind: 'answer', say: 'How much came in this week?', reply: 'In ₹4.2 L, out ₹3.1 L. Closing ₹15.9 L.', tools: ['cash_book'] }], phase: 'V1', module: 'accounts', about: 'Every cash box and bank account: opening, money in, money out, closing, day by day.', example: 'HDFC current: opening ₹8.5 L, in ₹10 L, out ₹2.6 L, closing ₹15.9 L.', tracker: 'ACC-07', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'], related: [{ title: 'Money', url: '/finance/money' }] },
      { title: 'Bank reconciliation', url: '/accounts/bank-rec', status: 'built', whatsappNone: "Import the bank's statement here; Mesiri matches it to what was recorded on WhatsApp and here.", phase: 'V1', module: 'accounts', about: "A bank account's statement (CSV from net banking) matched to the books: same amount within a few days by itself, the rest matched by hand, booked in one tap (bank charges, interest) or left out with a reason.", example: 'HDFC current, November: 214 lines, 205 matched by Mesiri, 6 bank charges booked, 3 cheques not cleared yet.', tracker: 'ACC-13', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'], related: [{ title: 'Cash & bank book', url: '/accounts/cash-bank' }] },
      { title: 'Day book', url: '/accounts/day-book', status: 'built', whatsappNone: "The books are kept by themselves from what is recorded on WhatsApp and here; read them on this page.", phase: 'V1', module: 'accounts', about: 'Every voucher of a period, day by day: purchases, payments, receipts, sales, contra and journals, posted from the records on their own.', example: '6 Nov: 31 vouchers, ₹4.6 L moved.', tracker: 'ACC-05', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Tally export', url: '/accounts/tally', status: 'built', whatsappNone: "The books are kept by themselves from what is recorded on WhatsApp and here; read them on this page.", phase: 'V1', about: "A period's expenses and payments as Tally vouchers, with their ledgers, for the accountant to import. One way.", example: "October: 312 expenses and 41 payments in one file; GST split to Input GST.", tracker: 'NXT-12', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Vouchers', url: '/accounts/vouchers', status: 'planned', phase: 'Later', about: 'Payment, receipt, journal and contra entries, numbered and approved.', example: 'PV-0231: ₹50,000 to Malabar Hardware, approved by the GM.', roles: MONEY_ROLES },
      { title: 'GST', url: '/accounts/gst', status: 'built', whatsapp: [{ kind: 'answer', say: 'GST for October?', reply: '₹1.86 L to pay after ₹62,000 credit.', tools: ['gst_summary'] }], phase: 'V1', module: 'accounts', about: 'Output GST on RA bills and input GST you can claim, net payable in GSTR-3B terms, IGST or CGST + SGST by state; every bill with its GSTIN; credit missed and why.', example: 'October: ₹1.86 L output, ₹30,600 input, ₹1.55 L payable; ₹90 missed (supplier with no GSTIN).', tracker: 'ACC-10', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'TDS', url: '/accounts/tds', status: 'built', whatsappNone: "The books are kept by themselves from what is recorded on WhatsApp and here; read them on this page.", phase: 'V1', module: 'accounts', about: 'TDS deducted from subcontractors (194C), deposited or due by the 7th; TDS clients deducted from your RA bills, to claim.', example: 'October: ₹840 deducted from Ajay Tiling, due 7 Nov; clients deducted ₹20,600.', tracker: 'ACC-11', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Cash flow', url: '/accounts/cash-flow', status: 'built', whatsapp: [{ kind: 'answer', say: 'Will I have enough cash this month?', reply: 'Expected to run short from 12 Jan, by ₹4 L at most on 20 Jan.\nCash today ₹6.2 L · in ₹5 L · out ₹11.8 L (suppliers ₹7 L)', tools: ['cash_ahead'] }], phase: 'V1', module: 'accounts', about: 'Money coming in and going out each week from today: client bills owed, supplier and subcontractor bills, deliveries not billed, open orders, wages, GST and TDS, and the cash it leaves.', example: 'Week of 30 Nov: ₹6 L in from RA-03, ₹4.2 L out to suppliers and wages; cash after ₹3.1 L.', tracker: 'ACC-18, MP-06, UXA-10', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Profit & loss', url: '/accounts/pl', status: 'built', whatsapp: [{ kind: 'answer', say: 'Are we in profit this month?', reply: 'Yes, ₹2.4 L profit on ₹10.3 L billed.', tools: ['profit_and_loss'] }], phase: 'V1', module: 'accounts', about: "The company's (or a project's, or a site's) income and costs for a period: gross and net profit, against the period before or last year.", example: 'October: ₹10.3 L billed, ₹2.9 L cost, ₹7.4 L profit (72%).', tracker: 'ACC-06', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Balance sheet', url: '/accounts/balance-sheet', status: 'built', whatsappNone: "The books are kept by themselves from what is recorded on WhatsApp and here; read them on this page.", phase: 'V1', module: 'accounts', about: 'What the company owns and owes on a date, with the year\'s profit in capital.', example: 'As on 31 Oct: bank ₹15.9 L, receivables ₹6.4 L, payables ₹2.1 L.', tracker: 'ACC-06', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Trial balance', url: '/accounts/trial-balance', status: 'built', whatsappNone: "The books are kept by themselves from what is recorded on WhatsApp and here; read them on this page.", phase: 'V1', module: 'accounts', about: 'Every ledger balance in its group, debits equal to credits, for the company, a project or a site; checked against Money, suppliers and Receivables.', example: '214 ledgers; debits = credits = ₹6.9 cr.', tracker: 'ACC-05, ACC-22', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Chart of accounts', url: '/accounts/chart', status: 'built', whatsappNone: "The books are kept by themselves from what is recorded on WhatsApp and here; read them on this page.", phase: 'V1', module: 'accounts', about: "The ledgers and groups the books use, in Tally's groups; a ledger per supplier, client, account and category made on its own.", example: 'Sundry creditors › Malabar Hardware; Direct expenses › Materials.', tracker: 'ACC-01', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Months', url: '/accounts/periods', status: 'built', whatsappNone: "The books are kept by themselves from what is recorded on WhatsApp and here; read them on this page.", phase: 'V1', module: 'accounts', about: 'Each month open or closed; a change after close is posted on the first open day and marked.', example: 'October closed by finance on 5 Nov; 1 bill changed after close.', tracker: 'ACC-02', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'] },
      { title: 'Fixed assets', url: '/accounts/assets', status: 'planned', phase: 'Later', about: 'Machines, vehicles and shuttering owned, with depreciation.', example: 'JCB bought ₹28 L in 2024, written down to ₹21 L.', roles: MONEY_ROLES },
      { title: 'Year end', url: '/accounts/year-end', status: 'planned', phase: 'Later', about: 'Lock a closed period so nobody changes it, and carry balances forward.', example: 'March 2026 locked by the CA on 15 May.', roles: MANAGERS },
    ],
  },
  {
    key: 'billing',
    title: 'Client billing',
    icon: ReceiptText,
    tone: 'green',
    about: 'Money you collect from the client, in stages against measured work.',
    section: 'money',
    pages: [
      { title: 'Clients', url: '/billing/clients', status: 'built', whatsappNone: "Clients and their contract terms are set up here.", phase: 'V1', about: 'Each client, their projects and contract values; the terms each RA bill uses.', example: 'Mr. Thomas: villa, ₹62 L contract, 5% retention.', tracker: 'NXT-01', roles: BILLING_ROLES },
      { title: 'RA bills', url: '/billing/ra-bills', status: 'built', whatsapp: [{ kind: 'answer', say: "What's billed on Green Villa so far?", reply: "3 RA bills: ₹48 L billed, ₹41 L received, ₹2.4 L retention held.", tools: ['ra_bills'] }], phase: 'V1', about: 'Running bills from the work site measured since the last bill × the client rates, with retention, advance recovery, GST and TDS worked out; printed on your letterhead.', example: 'RA-04: ₹12.6 L of work in October, ₹11.9 L net after retention and TDS.', tracker: 'NXT-02', roles: BILLING_ROLES, related: [{ title: 'BOQ & budget', url: '/boq' }] },
      { title: 'Variations', url: '/billing/variations', status: 'built', whatsappNone: "Variations are priced, sent and approved here; once approved, the site's work on them is reported on WhatsApp as usual.", phase: 'V1', about: 'Extra or changed work the client asked for: priced, sent, approved, then on the BOQ so it is measured and billed like any line.', example: 'VO-03 extra balcony: 20 sqm × ₹3,500 = ₹70,000, approved by Mr. Thomas on 18 Nov; 12 sqm billed on RA-04.', tracker: 'NXT-04, CC-24', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'], related: [{ title: 'RA bills', url: '/billing/ra-bills' }, { title: 'BOQ & budget', url: '/boq' }] },
      { title: 'Payments received', url: '/billing/receipts', status: 'planned', phase: 'Later', about: 'Money in from clients, and the share held back until handover (retention).', example: 'Received ₹12 L of RA bill 4; 5% (₹63,000) held.', roles: MONEY_ROLES },
      { title: 'Client view', url: '/billing/client-view', status: 'built', whatsappNone: "The client's link is made and shared from here.", phase: 'V1', about: 'A link the house owner opens on the phone, no login: progress, milestones, photos from approved site reports, bills and payments. Never rates or costs.', example: 'Mr. Thomas sees his villa at 42%, the slab done on 3 Nov, RA-02 ₹2.6 L due.', tracker: 'CV-01..CV-03', roles: BILLING_ROLES, related: [{ title: 'RA bills', url: '/billing/ra-bills' }, { title: 'Clients', url: '/billing/clients' }] },
    ],
  },
  {
    key: 'equipment',
    title: 'Equipment',
    icon: Truck,
    tone: 'teal',
    about: 'Machines, vehicles, and reusable items like shuttering that go missing quietly.',
    module: 'equipment',
    section: 'site',
    pages: [
      { title: 'Machines', url: '/equipment', status: 'built', whatsapp: [{ kind: 'save', say: "JCB 6 hrs, 2 hrs breakdown, 30 L diesel", reply: "Machine log, Main building\nJCB: 6 hrs, 2 hrs breakdown\nDiesel: 30 L", tools: ['log_machines'] }], phase: 'V1', about: 'Every machine on every site: hours worked, idle and broken down, diesel, hire cost, service due.', example: 'JCB 6 hours today at ₹1,100 an hour, 30 L diesel.', tracker: 'NXT-11' },
      { title: 'Daily log', url: '/equipment/log', status: 'built', whatsapp: [{ kind: 'save', say: "Mixer 8 hrs, roller broke down 3 hrs", reply: "Machine log, Main building\nMixer: 8 hrs\nRoller: breakdown 3 hrs", tools: ['log_machines'] }], phase: 'V1', about: "One day, every machine: the evening's figures in one screen.", example: 'JCB 6 h, mixer 8 h, roller broke down 3 h.', tracker: 'NXT-11' },
      { title: 'Hire check', url: '/equipment/hire', status: 'built', whatsapp: [{ kind: 'answer', say: "Does the JCB bill match our hours?", reply: "JCB, October: billed 186 hrs, logged 171 hrs. The bill has 15 hrs more.", tools: ['hire_check'] }], phase: 'V1', about: 'The hire bill against the hours recorded on site.', example: 'Bill says 220 h; 186 h recorded: ₹37,400 more than the site says.', tracker: 'NXT-13', roles: MONEY_ROLES },
      { title: 'Vehicles', url: '/equipment/vehicles', status: 'built', whatsapp: [{ kind: 'save', say: "Tipper 6 trips of sand, 40 L diesel", reply: "Vehicle log, Main building\nTipper: 6 trips, sand\nDiesel: 40 L", tools: ['log_machines'] }], phase: 'V1', about: 'Company vehicles: trips, fuel and who drove.', example: 'Tipper: 6 trips of sand today, 40 L diesel.', tracker: 'NXT-15' },
      { title: 'Shuttering & tools', url: '/equipment/assets', status: 'built', whatsapp: [{ kind: 'save', say: "Sent 60 shuttering plates from the villa to Chennai", reply: "Move\nShuttering plates: 60, Green Villa to Chennai", tools: ['record_transfer'] }], phase: 'V1', about: 'Which site holds how many plates, props and tools.', example: '400 plates at the villa, 60 sent to Chennai.', tracker: 'NXT-14' },
    ],
  },
  {
    // UX-04: setup in one place, at the bottom of the sidebar (admins). Its pages keep their addresses.
    key: 'settings',
    title: 'Settings',
    icon: SettingsIcon,
    tone: 'indigo',
    about: 'Your company, projects and sites, team and WhatsApp.',
    section: 'settings',
    pages: [
      { title: 'Settings', url: '/settings', status: 'built', whatsappNone: "Everything here is set up once, on the dashboard.", phase: 'V1', about: 'Everything you set up once: company, projects and sites, team, WhatsApp, modules.', example: 'Add a site; invite the engineer; set the report time.', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN'] },
      { title: 'Projects & sites', url: '/projects', status: 'built', whatsapp: [{ kind: 'save', say: "Add site Block B to Lake View", reply: "New site in Lake View\nBlock B", tools: ['add_site'] }], phase: 'V1', about: 'Each project, its sites and who gets its reports.', example: 'Villa Kakkanad: Main building, Compound wall.', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN'] },
      { title: 'Team', url: '/team', status: 'built', whatsapp: [{ kind: 'save', say: "Add Arun 98470 12345 as site engineer at Green Villa", reply: "Add to Green Villa\nArun, site engineer, 98470 12345", tools: ['add_person'] }], phase: 'V1', about: 'Everyone who reports to or reads from Mesiri, with their role and sites.', example: 'Arun, site engineer, Main building.', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN'] },
      { title: 'Company', url: '/company', status: 'built', whatsappNone: "Set here. On WhatsApp, Mesiri asks once for a photo of your letterhead and our team fills it in.", phase: 'V1', about: 'Company details, letterhead, logo and report settings.', example: 'GSTIN, address and logo on every PDF.', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN'] },
      { title: 'WhatsApp', url: '/whatsapp', status: 'built', whatsappNone: "This page shows the WhatsApp conversations themselves.", phase: 'V1', about: 'Conversations with Mesiri, every message, and scheduled messages.', example: "Arun's 6 pm update and Mesiri's reply.", roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN'] },
      { title: 'Bring your data', url: '/bring-data', status: 'built', whatsappNone: "Lists come in from Excel here. Anything else: send the file to Mesiri on WhatsApp with a line saying what it is.", phase: 'V1', about: 'Everything you already have, brought into Mesiri in one place: sites, team, materials and vendors, the BOQ, drawings. Each shows whether it is in yet.', example: 'Upload your materials Excel and your BOQ; send anything else to Mesiri on WhatsApp.', tracker: 'SS-32', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN'] },
      { title: 'Activity log', url: '/settings/activity', status: 'built', whatsappNone: "Every change, from WhatsApp or here, is listed on this page by itself.", phase: 'V1', about: 'Who changed what, when: every save, edit, delete and approval, on the web and on WhatsApp, newest first. Read only.', example: 'Meera · Submit RA bill RA-02 · 4:10 pm · Web.', tracker: 'ADM-01, ADM-02', roles: ['ADMIN', 'OWNER', 'SUPER_ADMIN'] },
      { title: 'AI apps', url: '/settings/ai-apps', status: 'built', whatsappNone: "This is where ChatGPT, Claude or Gemini are connected to Mesiri; WhatsApp is Mesiri itself.", phase: 'V1', about: 'Use Mesiri from ChatGPT, Claude or Gemini: look things up and record updates, as you. The address to add, your entries and what happened to each, and the apps you connected. Admins choose if entries wait to be accepted.', example: 'Tell Claude: 50 bags cement came to Green Villa.', tracker: 'AIC-01, AIC-02, AIC-06', module: 'ai_apps' },
    ],
  },
]

/** Pages with their module, flat. */
export const ALL_PAGES = MODULE_GROUPS.flatMap((group) => group.pages.filter((page) => !page.shortcut).map((page) => ({ group, page })))

/** Planned pages own a route each; the placeholder page reads them from here. */
export const PLANNED_PAGES = ALL_PAGES.filter((p) => p.page.status === 'planned')

/** The module and page an address belongs to (for the breadcrumb and the placeholder). */
/** Record pages whose address sits under another module but which are a module page of their own: a project's BOQ
 *  lives under /projects, yet it is the BOQ, not "Projects & sites". One table, so the breadcrumb, the sidebar, the
 *  tab title, the ? help, the page strip and the WhatsApp button all agree. */
const SAME_AS: [RegExp, string][] = [[/^\/projects\/[^/]+\/boq\/?$/, '/boq']]

/** The module page's own address for an address that is the same page (`SAME_AS`), else the address itself. */
export function pagePath(pathname: string): string {
  return SAME_AS.find(([pattern]) => pattern.test(pathname))?.[1] ?? pathname
}

export function findPage(pathname: string, search = ''): { group: ModuleGroup; page: ModulePage } | null {
  const alias = pagePath(pathname)
  if (alias !== pathname) {
    pathname = alias
    search = ''
  }
  const view = new URLSearchParams(search).get('view')
  let best: { group: ModuleGroup; page: ModulePage; score: number } | null = null
  for (const entry of ALL_PAGES) {
    const [path, query] = entry.page.url.split('?')
    if (pathname !== path && !pathname.startsWith(`${path}/`)) continue
    const pageView = new URLSearchParams(query ?? '').get('view')
    // A view of a page matches only its own ?view=; the first view of a page is its default.
    if (pageView && view && pageView !== view) continue
    const score = path.length * 10 + (pageView && pageView === view ? 5 : 0) + (pathname === path ? 1 : 0)
    if (!best || score > best.score) best = { ...entry, score }
  }
  return best ? { group: best.group, page: best.page } : null
}

/** Icons for the few built pages the sidebar shows as plain links. */
export const PAGE_ICONS: Record<string, LucideIcon> = {
  '/home': House,
  '/today': CalendarDays,
  '/tasks': ListChecks,
  '/tasks?view=all': ListTodo,
  '/tasks?view=overdue': AlarmClock,
  '/tasks?view=done': CircleCheck,
  '/tasks/checklists': ClipboardCheck,
  '/reports': FileText,
  '/issues': AlertCircle,
  '/site-log': Activity,
  '/analytics': BarChart3,
  '/site/quality': ClipboardCheck,
  '/reports/period': CalendarRange,
  '/site/approvals': Stamp,
  '/site/safety': ShieldAlert,
  '/site/snags': ListTodo,
  '/boq': Calculator,
  '/planning/setup': Rocket,
  '/planning/schedule': CalendarRange,
  '/planning/materials': PackageSearch,
  '/planning/places': Layers,
  '/planning/live': MapPinned,
  '/planning/documents': FolderOpen,
  '/planning/drawing-check': FileSearch,
}
