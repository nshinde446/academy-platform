"""Single source of the Academy Platform user guide (KT pack).

``build_guide.py`` turns this into the web guide (index.html) and the Word
document, so the two never drift apart. Screenshots come from
``scripts/kt/capture.mjs`` (local demo data — every name in them is made up).

Shape:
  ROLES      — who uses the system and what they see
  CHAPTERS   — [{id, title, intro, sections: [Section…]}]
  Section    — {id, title, img, roles, what, steps, tips}
"""

TITLE = "Academy Platform — User Guide"
SUBTITLE = "Knowledge-transfer guide for every role: admins, academics, coordinators, accounts, payroll and staff"
VERSION = "Version 1.0 · December 2026 · covers releases up to PR #228 (migration 0084)"

# Role key → (display name, who it is for, what they see first)
ROLES = [
    ("Super Admin", "Owner / director. Full access to everything, including payroll, users and settings.",
     "Home dashboard; the full sidebar including Payroll and Administration."),
    ("Branch Admin", "Branch manager. Same day-to-day access as Super Admin for the branch.",
     "Home dashboard; full sidebar. Some actions (manual day-marking) stay Super-Admin-only."),
    ("Academic Head", "Owns academics: timetable, lectures, syllabus, teacher approvals.",
     "Home dashboard; academic sections (Students, Teachers, Lectures, Attendance, Tests, Performance)."),
    ("Teacher (admin login)", "A teacher given an office-side login for academic work.",
     "Home dashboard with the academic sections."),
    ("Floor Coordinator", "Runs attendance and scheduling for assigned batches only.",
     "Attendance (their batches), Students, Teachers, Lectures, Test Portal, Performance."),
    ("Accounts", "Fees and collections. Sees attendance only where a manager granted it.",
     "Home, Accounts (fees), Attendance (if granted), Payroll report."),
    ("Payroll Admin", "Prepares monthly payroll from staff attendance.",
     "Home, the academic sections, and the Payroll section."),
    ("Staff Portal — Teaching", "Every teacher, with their own employee-code login.",
     "My Day overview, Attendance, Productivity, Leave, Late / Early, First Lecture, Weekend Work, "
     "Weekend Plan, Self-Assessment, Profile."),
    ("Staff Portal — Non-teaching", "Office, housekeeping, security and other staff.",
     "My Day overview, Attendance, Leave, Late / Early, Weekend Work, Profile."),
]

# Access matrix: feature → roles that can open it (SA BA AH T FC AC PA SP-T SP-N)
MATRIX_COLS = ["Super Admin", "Branch Admin", "Academic Head", "Teacher", "Floor Coord.",
               "Accounts", "Payroll Admin", "Staff (Teaching)", "Staff (Non-teach.)"]
MATRIX = [
    ("Home dashboard",              "YYYY-YY--"),
    ("Today (live roster)",          "YYYY--Y--"),
    ("Students",                     "YYYYY-Y--"),
    ("Teachers",                     "YYYYY-Y--"),
    ("Staff, shifts, late fine",     "YY-------"),
    ("Lectures / timetable",         "YYYYY-Y--"),
    ("Attendance (students)",        "YYYYggY--"),
    ("Staff attendance register",    "YY-------"),
    ("Test Portal & rank lists",     "YYYYY-Y--"),
    ("Performance analytics",        "YYYYY-Y--"),
    ("Materials, Question Bank, Papers", "YYYY--Y--"),
    ("Courses, Batches, Syllabus",   "YYYY--Y--"),
    ("Payroll",                      "YY---YY--"),
    ("Users, Staff Accounts, Access Control", "YY-------"),
    ("Leave Requests / Settings",    "YY-------"),
    ("Approvals (weekend plans, stars)", "YYY------"),
    ("Accounts (fees)",              "YY---Y---"),
    ("Audit Log, WhatsApp Log, Settings", "YY-------"),
    ("Staff Portal (My Day …)",      "-------YY"),
]
MATRIX_NOTE = ("Y = full access · g = only for granted / assigned batches · – = not available. "
               "The sidebar shows each person only what their role can open, and the server checks "
               "every request again, so a hidden screen cannot be reached by typing its address.")


def S(id, title, img, roles, what, steps=(), tips=()):
    return {"id": id, "title": title, "img": img, "roles": roles, "what": what,
            "steps": list(steps), "tips": list(tips)}


ADMIN = "Super Admin, Branch Admin"
ACAD = "Super Admin, Branch Admin, Academic Head, Teacher, Payroll Admin"

CHAPTERS = [
    {
        "id": "start", "title": "Getting started",
        "intro": "How to sign in, find your way around and keep your account safe. Read this first.",
        "sections": [
            S("login", "Signing in", "common/login.png", "Everyone",
              "One sign-in page for everybody. Office users sign in with their email address; staff "
              "sign in with their employee code (for example 10001).",
              ["Open the academy web address in Chrome, Edge or Safari (works on phones too).",
               "Type your email, or your employee code if you are staff.",
               "Type your password and press Sign in.",
               "First sign-in with a temporary password: you are asked to set your own password "
               "before anything else opens."],
              ["After 5 wrong passwords the account locks for 15 minutes. An admin can unlock it "
               "from Staff Accounts → Reset.",
               "Forgot your password? Ask an admin to reset it; you will choose a new one at next sign-in."]),
            S("home", "Home dashboard and the sidebar", "super-admin/home.png", ACAD,
              "The Home page is the branch console: today's lectures, upcoming leaves and late "
              "arrivals, items needing attention and 30-day outcomes. The left sidebar lists every "
              "section your role can open.",
              ["Use the sidebar on the left to move between sections; NEW marks recently added ones.",
               "Today at a glance: planned, live, no-show and off-plan lectures for today.",
               "Upcoming Leaves & Late Arrivals: who is on leave, arriving late or leaving early "
               "in the next 14 days.",
               "Bottom-left: the bell (notifications), Password (change your password) and Sign out."],
              ["The bell shows a red count of unread notifications. Click one to jump to the "
               "related screen (leave request, late arrival, fine decision …).",
               "On a phone the sidebar folds into a menu button at the top."]),
        ],
    },
    {
        "id": "daily", "title": "Daily operations",
        "intro": "The screens used every day to run classes: the live roster, students, teachers and lectures.",
        "sections": [
            S("today", "Today — live lecture roster", "super-admin/today.png", ACAD,
              "Every lecture scheduled today with its live status: done, live, pending or overdue, "
              "and teacher no-shows. Use it through the day to make sure every class starts.",
              ["Open Today from the sidebar. Use ◀ ▶ to look at another day.",
               "Overdue cards (red) are lectures past their start time that have not been started.",
               "Open a lecture to start it, mark a substitute or record a no-show."],
              ["Overdue counts also appear on Home → Today at a glance."]),
            S("students", "Students list", "super-admin/students.png", ACAD + ", Floor Coordinator",
              "All active students with PRN, class, target exam, stream, batch, rank, average score, "
              "attendance %, DPP and fee status. Filters across the top narrow the list.",
              ["Search by name or PRN, or filter by class, target, fees and batch.",
               "Change fee status or stream directly from the row's drop-down.",
               "Click a name to open the student's full profile.",
               "Export CSV downloads the filtered list."],
              ["Cancel Admission moves a student to the Cancelled tab (nothing is deleted; it can "
               "be restored)."]),
            S("students-create", "Adding a student", "super-admin/students-create.png", ACAD + ", Floor Coordinator",
              "Create one student by hand. Required fields are marked *.",
              ["Students → Create Student.",
               "Fill First name, Last name, Standard and Target exam (required); add phone, parent "
               "mobile, roll number, RFID and gender if known.",
               "Create. Then add the student to a batch from Batches or the student profile."],
              ["Parent Mobile is used for WhatsApp attendance alerts — enter it carefully."]),
            S("students-import", "Importing students in bulk", "super-admin/students-import.png", ACAD,
              "Upload the admission sheet (Excel/CSV). The import shows a preview first, creates "
              "missing batches, skips duplicates and can be undone.",
              ["Students → Import Students → choose the file.",
               "Check the preview: rows to create, duplicates, and any errors per row.",
               "Confirm the import."],
              ["Every import is recorded, so a wrong import can be undone as a whole."]),
            S("student-profile", "Student profile", "super-admin/student-profile.png", ACAD,
              "One student's attendance calendar, test history with batch and institute rank, "
              "and contact details.",
              ["Open from Students by clicking the name.",
               "Attendance: switch between Calendar and Log; ‹ › changes the month.",
               "Test history lists every test with marks, % and ranks."]),
            S("teachers", "Teachers", "super-admin/teachers.png", ACAD + ", Floor Coordinator",
              "Teacher list with subject, experience, lectures in the last 30 days, substitution "
              "rate and average student outcome. Links to the productivity and activity reports.",
              ["Create Teacher or Import Teachers to add teachers.",
               "Click a teacher to see their lectures and secondary subjects.",
               "Productivity report and Faculty activity open the teacher reports."]),
            S("teacher-profile", "Teacher profile and secondary subjects", "super-admin/teacher-profile.png", ACAD,
              "A teacher's planned lectures, substitutions and cancellations for a date range, and the "
              "subjects they may also teach for specific batches.",
              ["Pick a date range at the top.",
               "Also teaches: choose a subject and batches → Add secondary subject. The teacher can "
               "then be scheduled for that subject in those batches."]),
            S("teachers-productivity", "Teacher productivity report", "super-admin/teachers-productivity.png", ACAD,
              "Present days, total lectures, scheduled vs delivered hours per teacher, with "
              "subject-wise charts.",
              ["Pick Daily / Weekly / Monthly / Custom and a teacher (or All).",
               "Export Excel or Export PDF."]),
            S("teachers-faculty-activity", "Faculty activity", "super-admin/teachers-faculty-activity.png", ACAD,
              "Day-by-day activity for one teacher, and a cumulative summary for all teachers.",
              ["Choose a teacher and a day → Download.",
               "For the summary choose a range and format (PDF/Excel) → Download."]),
            S("lectures", "Lectures — schedule", "super-admin/lectures.png", ACAD,
              "The timetable. Shows this week's counts, lectures that still need an end-of-day "
              "update, the makeup queue and DPP coverage.",
              ["Schedule Lecture adds one lecture; Import schedule uploads a timetable file.",
               "End of Day: record actual start/end for a lecture that is already past.",
               "Record Makeup: reschedule a cancelled or no-show lecture.",
               "Use the Schedule / Calendar / Insights switch at the top."],
              ["A teacher can only be scheduled for subjects they are assigned (core or secondary).",
               "Teacher leaves block their lectures automatically once approved."]),
            S("lectures-schedule", "Scheduling a lecture", "super-admin/lectures-schedule.png", ACAD,
              "Add one lecture: batch, subject, teacher, classroom, date and time.",
              ["Lectures → Schedule Lecture.",
               "Pick the batch, subject and teacher (only qualified teachers appear), room, date "
               "and start/end time → Save."]),
            S("lectures-calendar", "Lectures — calendar", "super-admin/lectures-calendar.png", ACAD,
              "Week view of every lecture by day. ← Prev / Next → moves between weeks."),
            S("lectures-insights", "Lectures — insights", "super-admin/lectures-insights.png", ACAD,
              "Teacher productivity over time: lectures taught, hours, punctuality, student turnout, "
              "reliability and no-shows."),
        ],
    },
    {
        "id": "attendance", "title": "Student attendance",
        "intro": "Students punch on the biometric (BioMax) terminals; the system turns punches into "
                 "daily Present / Late / Absent records automatically. The Attendance screen has "
                 "eight views in the left rail.",
        "sections": [
            S("attendance", "Attendance — overview", "super-admin/attendance.png",
              ACAD + ", Floor Coordinator (own batches), Accounts (if granted)",
              "The strip at the top shows today's present %, absent count (parents are notified "
              "automatically), batches in session and defaulters below 75%. Pick a view on the left.",
              [], ["A Floor Coordinator sees only Today at a glance, Batch month grid and Day "
                   "register, for their own batches."]),
            S("attendance-overview", "Today at a glance", "super-admin/attendance-overview.png", ACAD + ", Floor Coordinator (own batches)",
              "Each batch's present percentage right now."),
            S("attendance-defaulters", "Defaulters", "super-admin/attendance-defaulters.png", ADMIN + ", Academic Head",
              "Students below 75% this month, worst first, so you can act before exam eligibility cut-offs."),
            S("attendance-month", "Batch month grid", "super-admin/attendance-month.png", ACAD + ", Floor Coordinator (own batches)",
              "Every student × every day for a batch, to spot chronic absence patterns.",
              ["Pick the batch and month; cells show P / L / A."]),
            S("attendance-day", "Day register", "super-admin/attendance-day.png", ACAD + ", Floor Coordinator (own batches)",
              "One day's campus in/out times for every student, with missed sign-offs.",
              ["Pick the date and batch.",
               "Super Admin only: mark a student present by hand when the device missed them."]),
            S("attendance-lecture", "Mark a lecture", "super-admin/attendance-lecture.png", ACAD,
              "Take a single lecture's roster by hand, or fill it from the punches.",
              ["Pick the batch and lecture; mark each student; Save."]),
            S("attendance-reports", "Download reports", "super-admin/attendance-reports.png", ACAD,
              "Biometric day-wise and batch-wise summaries, ledgers and registers as PDF/Excel."),
            S("attendance-device", "Device sync", "super-admin/attendance-device.png", ADMIN,
              "Compare students in the system with users enrolled on the BioMax terminals and fix "
              "mismatches (missing faces, wrong IDs)."),
        ],
    },
    {
        "id": "staff", "title": "Staff, staff attendance and late fines",
        "intro": "Staff (teaching and non-teaching) punch on the same terminals. The system judges "
                 "each day against the rules: teachers against their first lecture, non-teaching "
                 "staff against their shift start. Late days are fined by the slab rules.",
        "sections": [
            S("staff", "Staff roster", "super-admin/staff.png", ADMIN,
              "Every staff member by department with code, designation and teacher link. The "
              "buttons at the top open Reports, Shifts, Exceptions, Late Fine and Date Wise.",
              ["Filter by department.",
               "Sync teachers creates staff records for teachers that don't have one."],
              ["Each department has its own employee-code range (e.g. Teaching 10001–10999, "
               "Office 20001–20999)."]),
            S("staff-add", "Adding a staff member", "super-admin/staff-add.png", ADMIN,
              "Add Staff: department, code (suggested from the department's range), name, "
              "designation, shift times and staff type (teaching / non-teaching).",
              ["Staff → Add Staff, fill the form, Save.",
               "To give them a portal login: Staff Accounts (see Administration)."]),
            S("attendance-staff", "Staff day register", "super-admin/attendance-staff.png", ADMIN,
              "Attendance → Staff attendance: one day's in/out for all staff with flags, late "
              "minutes and fine. Late-arrival and early-leave notices show under the flags.",
              ["Pick the date and department.",
               "Status WOF means the absence falls inside the month's weekly-off allowance "
               "(see Glossary)."]),
            S("staff-late-fine", "Late Fine Report and Late fine review", "super-admin/staff-late-fine.png", ADMIN,
              "Download one staff member's late-fine report, and review every fined day: keep or "
              "waive it, with a note the staff member can see.",
              ["Report: pick the staff member and dates → PDF or Excel → Download report. The "
               "column 'First Lecture Time' (teachers) or 'Shift Start Time' (non-teaching) is what "
               "the day was judged against.",
               "Review: pick the dates and a filter (Informed in advance / Not reviewed …).",
               "Each fined day shows the staff member's reason if they gave one, flagged "
               "'Informed after start', 'Informed after arrival' or 'Later than informed'.",
               "Click Keep or Waive, add an optional note, confirm."],
              ["A waived fine is removed everywhere: report, register, portal and payroll.",
               "Decisions lock once that month's payroll is closed."]),
            S("staff-exceptions", "Exceptions", "super-admin/staff-exceptions.png", ADMIN,
              "Month view of everything unusual: fine summary per person, late days, lecture "
              "missed, short hours, incomplete punches, comp-off and manual punches.",
              ["Switch tabs across the top; Export Excel for the selected tab."]),
            S("staff-exceptions-calendar", "Staff calendar", "super-admin/staff-exceptions-calendar.png", ADMIN,
              "One staff member's month as a calendar.", ["Exceptions → Staff calendar → pick the staff member."]),
            S("staff-shifts", "Shifts", "super-admin/staff-shifts.png", ADMIN,
              "Each staff member's weekly shift (start/end per weekday, weekly off) and one-day "
              "shift changes.",
              ["Edit sets the weekly pattern.", "Add one-day shift overrides a single date."]),
            S("staff-attendance-rules", "Attendance rules", "super-admin/staff-attendance-rules.png", ADMIN,
              "The fine rule (slabs by minutes late, or a fixed amount), grace minutes, monthly cap, "
              "minimum hours and half-day rule.",
              ["Change a rule → Save rules.",
               "Recalculate past days re-judges a date range with the current rules."],
              ["Changing rules does not change days already recorded until you Recalculate."]),
            S("staff-reports", "Staff reports", "super-admin/staff-reports.png", ADMIN,
              "TeamOffice-style reports: Performance grid, Present, Absent, Late IN, Early OUT, "
              "Over Time, Half Day, Mis Punch and more.",
              ["Choose the report, frequency, format, departments and staff → Download report."]),
            S("staff-date-wise", "Date Wise attendance", "super-admin/staff-date-wise.png", ADMIN,
              "One row per staff member, one coded cell per day (P, A, L, HD, WO, WOF, HL) with totals.",
              ["Pick the department and dates (up to 62 days) → Download report."]),
        ],
    },
    {
        "id": "tests", "title": "Tests, rank lists and performance",
        "intro": "Schedule a test, upload marks (ZipGrade OMR export or a marks CSV per subject), "
                 "and the rank list builds itself. Performance turns marks into analytics and "
                 "parent-meeting reports.",
        "sections": [
            S("test-portal", "Test Portal", "super-admin/test-portal.png", ACAD + ", Floor Coordinator",
              "All tests with their status: Awaiting results, Review (unmatched rows) or Ready.",
              ["Schedule test: name, batches (one test can cover several batches), subjects with "
               "maximum marks, date.",
               "Click a test to upload its results and open its rank list."]),
            S("test-portal-ranklist", "Uploading marks and the rank list", "super-admin/test-portal-ranklist.png",
              ACAD + ", Floor Coordinator",
              "Upload one CSV per subject (or the ZipGrade CSV). Students are matched by PRN; rows "
              "that don't match go to Needs review.",
              ["Upload <Subject> CSV for each subject (use Sample CSV for the format: Student "
               "Name, PRN Number, Marks Obtained; AB = absent).",
               "Resolve or dismiss any rows under Needs review.",
               "Download PDF or Download Excel for the notice board."],
              ["Equal totals are separated automatically — PCM: Maths, then Physics, then "
               "Chemistry; PCB: Biology, then Physics, then Chemistry/Maths.",
               "When one test covers several batches, each student's batch shows next to the "
               "name in its own colour (screen, PDF and Excel)."]),
            S("performance", "Performance hub", "super-admin/performance.png", ACAD + ", Floor Coordinator",
              "Entry point for student, batch and academy analytics, compiled rank lists, PTM "
              "reports and MATRIX competitions."),
            S("performance-batch", "Batch performance", "super-admin/performance-batch.png", ACAD,
              "Average, topper and lowest per test, trend, marks distribution and each student's trend."),
            S("performance-academy", "Academy performance", "super-admin/performance-academy.png", ACAD,
              "Subject-wise comparison across batches and the monthly trend."),
            S("performance-compiled-new", "Compiled rank lists", "super-admin/performance-compiled-new.png", ACAD,
              "Combine several tests of a batch into one rank list.",
              ["Performance → Compiled rank lists → New list.",
               "Pick batch, test range and absent mode (A: absent counts 0; B: exclude the test)."]),
            S("performance-ptm-new", "PTM reports", "super-admin/performance-ptm-new.png", ACAD,
              "Parent-teacher meeting report per student (marks, attendance, trends) as PDF.",
              ["Performance → PTM reports → New report → pick batch and period → generate.",
               "Large batches are generated in the background; the bell tells you when ready."]),
            S("performance-matrix", "MATRIX competition", "super-admin/performance-matrix.png", ACAD,
              "Group competitions with live leaderboard, winner and certificate.",
              ["New competition → set groups and tests → lock → display on the classroom screen."]),
            S("performance-settings", "Performance rules", "super-admin/performance-settings.png", ADMIN,
              "Academy default for absent handling, minimum attendance to be ranked and tie-break "
              "subject priority."),
        ],
    },
    {
        "id": "content", "title": "Content and academics setup",
        "intro": "Study material, the question bank and paper generator, and the academic structure "
                 "(courses, batches, classrooms, academic years, syllabus).",
        "sections": [
            S("materials", "Study materials", "super-admin/materials.png", ACAD,
              "Upload PDFs (NCERT, DPP, notes, PYQ …) tagged by class, subject, exam and batch. "
              "Questions are extracted for the question bank.",
              ["+ Upload → choose files and tags."]),
            S("question-bank", "Question bank", "super-admin/question-bank.png", ACAD,
              "Every question with difficulty and status. Subject experts approve or reject "
              "questions waiting for review.",
              ["Filter on the left, pick a question to preview, edit, approve or reject."]),
            S("papers", "Papers (DPP / CPP / Test)", "super-admin/papers.png", ACAD,
              "Build a paper from approved questions and print a branded PDF.",
              ["Pick paper type, batch, subject and the easy/medium/hard mix → Auto-pick.",
               "Swap or remove questions, then save and download."]),
            S("courses", "Courses and subjects", "super-admin/courses.png", ACAD,
              "Courses (e.g. JEE, NEET) and their subjects.",
              ["Create Course; Subjects manages the subjects of a course."]),
            S("batches", "Batches", "super-admin/batches.png", ACAD,
              "Batches with course, capacity, class timing and exam date.",
              ["Create Batch; Edit sets the class start/end time used for Present vs Late."]),
            S("classrooms", "Classrooms", "super-admin/classrooms.png", ACAD, "Rooms and capacity."),
            S("academic-years", "Academic years", "super-admin/academic-years.png", ACAD, "Academic year records."),
            S("syllabus", "Syllabus", "super-admin/syllabus.png", ACAD,
              "Chapters and topics per subject; drives lecture topic tracking and DPP coverage.",
              ["Import Syllabus or Backfill master curriculum."]),
            S("insights", "Insights", "super-admin/insights.png", ACAD,
              "Adherence to plan, substitution, no-show and cancellation rates, with leaderboards."),
        ],
    },
    {
        "id": "payroll", "title": "Payroll",
        "intro": "Days-based payroll built from staff attendance. Each month: set required days and "
                 "holidays, review, decide extra-day requests, finalise, then lock once salaries are paid.",
        "sections": [
            S("payroll", "Payroll report", "super-admin/payroll.png", "Super Admin, Branch Admin, Payroll Admin, Accounts",
              "Per staff member: status, required days, worked days, paid holidays, banked days "
              "(start, change, end), unpaid days and late fine.",
              ["Pick month, year and department. Excel / PDF downloads the report.",
               "Needs attention lists people whose days don't add up yet."]),
            S("payroll-setup", "Month setup (monthly checklist)", "super-admin/payroll-setup.png", "Super Admin, Branch Admin, Payroll Admin",
              "The five steps for a month, in order.",
              ["1. Set required days (teaching / non-teaching) and paid holidays → Save.",
               "2. Review attendance (open the report, fix what it flags).",
               "3. Decide extra-day requests.",
               "4. Finalise the month (freezes figures and moves banked days).",
               "5. Mark as paid (lock)."],
              ["Required days also drive the automatic WOF: Weekly offs = days in month − "
               "required days. Set them at the start of the month."]),
            S("payroll-opening-balances", "Starting banked days", "super-admin/payroll-opening-balances.png",
              "Super Admin, Branch Admin, Payroll Admin",
              "Opening balance of banked (extra) days per staff member for the first payroll month.",
              ["Type values or Import Excel → Save."]),
            S("payroll-requests", "Extra-day requests", "super-admin/payroll-requests.png",
              "Super Admin, Branch Admin, Payroll Admin",
              "Requests to credit extra worked days; approve or reject.", ["Raise request to add one."]),
            S("payroll-settings", "Payroll settings", "super-admin/payroll-settings.png", "Super Admin, Branch Admin",
              "Module switch, paid-holiday treatment, go-live month, weekly off days, half days."),
        ],
    },
    {
        "id": "admin", "title": "Administration",
        "intro": "Users and logins, staff leave, approvals, access, fees, logs and notifications. "
                 "Super Admin and Branch Admin only.",
        "sections": [
            S("users", "Users (office logins)", "super-admin/users.png", ADMIN,
              "Office users and their role.",
              ["Add user: name, email, role → the user gets a temporary password and must change "
               "it at first sign-in.",
               "Manage: change role, reset password, disable."]),
            S("staff-accounts", "Staff Accounts (portal logins)", "super-admin/staff-accounts.png", ADMIN,
              "Portal logins for any staff member, any department. Shows status and last login.",
              ["Filter by department or status.",
               "Create the account for a staff member; they sign in with their employee code.",
               "Reset gives a new temporary password and unlocks a locked account; Disable blocks sign-in."]),
            S("leave-requests", "Leave requests", "super-admin/leave-requests.png", ADMIN,
              "Every department's leave requests with type, days and reason.",
              ["Pending tab → Approve or Reject (with a note).",
               "Approved teacher leave blocks their lectures in the timetable."],
              ["Admins are notified in the bell when a request arrives."]),
            S("leave-settings", "Leave settings", "super-admin/leave-settings.png", "Super Admin",
              "Yearly quota per leave type (Casual, Sick, Paid) and weekly-off opening balances.",
              ["Pick the year, enter days → Save quotas.",
               "WOF/LEAVE and Leave Without Pay have no yearly quota."]),
            S("weekend-work", "Weekend work", "super-admin/weekend-work.png", ADMIN,
              "Pre-approve staff to work on a Saturday/Sunday, then approve what they did.",
              ["Pick the weekend date and staff → Pre-approve.",
               "When they have written their work: Approve, Reject or Mark absent.",
               "Export Excel for the report."],
              ["Minimum 5 hours with IN and OUT punches is required for the day to count."]),
            S("approvals", "Approvals (weekend plans, self-assessments)", "super-admin/approvals.png",
              ADMIN + ", Academic Head",
              "Inbox of teachers' weekend plans and daily star self-assessments.",
              ["Review → read the details and the star breakdown.",
               "Approve, Reject or Mark absent, with a comment of at least 10 characters.",
               "When approving a self-assessment, set any office-rule deductions (break or mobile "
               "misuse, improper dress, misbehaviour)."]),
            S("access-control", "Access control", "super-admin/access-control.png", ADMIN,
              "Assign batches to Floor Coordinators and grant Accounts users attendance access.",
              ["Floor Coordinators: pick the coordinator, tick their batches.",
               "Accounts: pick the user, scope (whole branch or a batch) and optional expiry → Grant access."]),
            S("accounts", "Accounts (fees)", "super-admin/accounts.png", "Super Admin, Branch Admin, Accounts",
              "Daily fee follow-up: dues, commitments and overdue installments; forecast and course fees.",
              ["New fee profile sets a student's fee plan and installments.",
               "Daily Follow-Up shows who to call today."]),
            S("audit-log", "Audit log", "super-admin/audit-log.png", ADMIN,
              "Who changed what and when, filterable by user, module and action."),
            S("whatsapp-log", "WhatsApp log", "super-admin/whatsapp-log.png", ADMIN,
              "Every parent WhatsApp message with its delivery status."),
            S("settings", "Settings (WhatsApp notifications)", "super-admin/settings.png", ADMIN,
              "Master switch for parent WhatsApp messages, the daily digest, and the message templates."),
        ],
    },
    {
        "id": "roles", "title": "What other roles see",
        "intro": "The same application, trimmed to each role. The server enforces these limits.",
        "sections": [
            S("role-branch-admin", "Branch Admin", "branch-admin/landing.png", "Branch Admin",
              "Same Home and sidebar as Super Admin for the branch."),
            S("role-academic-head", "Academic Head", "academic-head/landing.png", "Academic Head",
              "Home plus the academic sections. Approves teachers' weekend plans and self-assessments "
              "in Approvals."),
            S("role-coordinator", "Floor Coordinator", "coordinator/landing.png", "Floor Coordinator",
              "Lands on Attendance, scoped to their assigned batches. Can add students, schedule "
              "lectures for their batches and upload test marks.",
              [], ["Batches are assigned in Administration → Access Control."]),
            S("role-coordinator-lectures", "Floor Coordinator — lectures", "coordinator/lectures.png",
              "Floor Coordinator", "A lean schedule of their batches' lectures with Schedule Lecture and Cancel."),
            S("role-accounts", "Accounts", "accounts/accounts.png", "Accounts",
              "Fees first. Attendance appears only for batches a manager granted.",
              [], ["Some Home panels stay empty for this role; that is expected."]),
            S("role-payroll", "Payroll Admin", "payroll-admin/payroll.png", "Payroll Admin",
              "The academic sections plus the full Payroll section."),
        ],
    },
    {
        "id": "portal", "title": "Staff Portal (teaching and non-teaching staff)",
        "intro": "Every staff member signs in with their employee code. Teachers see all items "
                 "below; non-teaching staff do not see Productivity, First Lecture, Weekend Plan or "
                 "Self-Assessment.",
        "sections": [
            S("p-overview", "My Day — overview", "portal-teacher/my-day.png", "All staff",
              "Month totals (present, half, absent, late days, late minutes, fine) and today: IN/OUT, "
              "status, first lecture, late minutes and today's lectures.",
              [], ["Today's fine shows 'Pending until day close' and is final after the day closes."]),
            S("p-attendance", "Attendance", "portal-teacher/attendance.png", "All staff",
              "Day-by-day IN/OUT, hours, late minutes, fine and status for any month.",
              ["‹ › changes month; Table or Grid view.",
               "Status codes: P present, L late, HD half day, A absent, WO weekly off, WOF weekly "
               "off from the month's allowance, HL holiday.",
               "A waived fine shows 'Waived (was ₹…)' with HR's note."]),
            S("p-leave", "Leave", "portal-teacher/leave.png", "All staff",
              "Balances per leave type, the apply form and your request history.",
              ["Pick the type (Casual, Sick, Paid, Leave Without Pay, WOF/LEAVE), dates, half day "
               "if needed, reason → Submit request.",
               "WOF/LEAVE uses this month's weekly-off allowance; the card shows how many are left.",
               "A pending request can be cancelled from the history."]),
            S("p-late", "Late arrival", "portal-teacher/late-early.png", "All staff",
              "Tell the office you'll be late: date, arrival time and reason. Works in advance or "
              "any time during the day itself, even after punching in.",
              ["Late / Early → Late arrival → date, arrival time, reason → Inform office.",
               "Submitting again for the same day updates the notice; Cancel removes it."],
              ["The late fine still applies by the rules; HR sees your reason and decides to keep or waive.",
               "Past days are closed — give the reason the same day."]),
            S("p-early", "Early leave", "portal-teacher/late-early-early-leave.png", "All staff",
              "Tell the office you're leaving early: date, leaving time and reason.",
              ["Late / Early → Early leave → fill in → Inform office."]),
            S("p-first-lecture", "First Lecture Time (teachers)", "portal-teacher/first-lecture.png", "Teaching staff",
              "When a day's first lecture is at a different time than the timetable, set it here. "
              "Your late arrival that day is judged against this time and it shows in the Late "
              "Fine Report.",
              ["Find the day → Set → time and optional reason → Save.",
               "Remove returns to the timetable time."],
              ["For today it can only be changed before the current first lecture time passes "
               "(shown as Locked afterwards)."]),
            S("p-self-assessment", "Self-Assessment — Star System (teachers)", "portal-teacher/self-assessment.png",
              "Teaching staff",
              "Record each day's work; stars are added automatically (e.g. regular lecture +1 each, "
              "lecture recording +2 each, weekly test responsibility +5).",
              ["Pick the date, choose a value for each item you did.",
               "Deductions marked Auto come from attendance and lectures (late entry, off/short "
               "lecture, no punch, informed/uninformed leave) and can't be edited.",
               "Save draft, or Submit for approval. A pending form can be withdrawn."],
              ["Conduct deductions (break/mobile misuse, dress, misbehaviour) are set by the approver."]),
            S("p-weekend-plan", "Weekend plan (teachers)", "portal-teacher/weekend-plan.png", "Teaching staff",
              "Plan work for a Saturday, Sunday or holiday and send it for approval.",
              ["Pick the date, + Add work line (type, batch, task, start and end) → Submit for approval."]),
            S("p-weekend-work", "Weekend work", "portal-teacher/weekend-work.png", "All staff",
              "Days you were pre-approved to work at the weekend; write what you did."),
            S("p-productivity", "Productivity (teachers)", "portal-teacher/productivity.png", "Teaching staff",
              "Your lectures, on-time %, delays, late minutes, present days and teaching hours."),
            S("p-profile", "Profile", "portal-teacher/profile.png", "All staff",
              "Your employment details (read only) and contact details you can update."),
            S("p-nonteaching", "Non-teaching staff view", "portal-staff/my-day.png", "Non-teaching staff",
              "The same portal without the teaching-only items."),
        ],
    },
]

ROUTINES = [
    ("Super Admin / Branch Admin — daily", [
        "Morning: Home → check Today at a glance and Upcoming Leaves & Late Arrivals.",
        "Through the day: Today → chase overdue lectures and no-shows.",
        "Attendance → Defaulters: follow up students below 75%.",
        "Leave Requests: approve or reject pending requests.",
        "Evening: Lectures → close out 'needs an end-of-day update' lectures."]),
    ("Super Admin / Branch Admin — weekly / monthly", [
        "Staff → Late Fine → Late fine review: keep or waive this week's fines.",
        "Approvals: clear weekend plans and self-assessments.",
        "Start of month: Payroll → Month Setup → set required days and holidays.",
        "Month end: Payroll report → fix 'Needs attention' → Finalise → Mark as paid."]),
    ("Academic Head", [
        "Lectures: keep the timetable current; record makeups.",
        "Test Portal: make sure every test has results uploaded; check Needs review.",
        "Performance → PTM reports before parent meetings.",
        "Approvals: review teachers' plans and star self-assessments."]),
    ("Floor Coordinator", [
        "Attendance → Today at a glance for your batches; Day register for missed sign-offs.",
        "Upload subject marks CSVs in Test Portal after each test."]),
    ("Teacher (Staff Portal)", [
        "Running late or leaving early? Late / Early → inform the office.",
        "Lecture at a different time today? First Lecture → set it before it starts.",
        "End of day: Self-Assessment → fill and submit.",
        "Need leave? Leave → apply; WOF/LEAVE for a weekly off."]),
    ("Non-teaching staff (Staff Portal)", [
        "Late / Early to inform the office; Leave to apply; Attendance to check your days and fines."]),
]

GLOSSARY = [
    ("PRN", "Student's permanent registration number; used to match marks and biometric punches."),
    ("Present / Late / Absent", "From the first punch against the batch's class start time (students) "
     "or the first lecture / shift start (staff)."),
    ("Late fine slabs", "Fine by minutes late, e.g. 1–5 min ₹200, 6–10 min ₹500, 11+ min ₹1000 "
     "(set in Attendance rules)."),
    ("WOF", "Weekly off taken from the month's allowance. Allowance = days in month − required days "
     "(Payroll Month Setup). The first absences of the month up to the allowance show as WOF; later "
     "ones stay Absent."),
    ("WOF/LEAVE", "Leave type for taking a planned weekly off; limited by this month's WOF allowance."),
    ("WO", "Fixed weekly off from the staff member's shift pattern."),
    ("Comp-off", "Work on a weekly off or holiday; no fine, credited in payroll."),
    ("First Lecture Time", "What a teacher's day is judged against: the timetable's first lecture, or "
     "the time the teacher set for that day."),
    ("Keep / Waive", "HR's decision on a fined day. Waive removes the fine everywhere, including payroll."),
    ("DPP / CPP", "Daily / Chapter Practice Paper, built in Papers."),
    ("Absent mode A / B", "A: an absent test counts as 0. B: the test is ignored for that student."),
    ("Banked days", "Extra days worked, carried forward in payroll to cover a shortfall."),
]

FAQ = [
    ("A staff member can't sign in.", "Staff Accounts → check the status. Locked or Must change "
     "password → Reset gives a new temporary password. No account → create it."),
    ("A punch is missing.", "Super Admin: Attendance → Day register / Staff attendance → add the "
     "punch by hand with a reason. It is marked Manual in every report."),
    ("A fine looks wrong.", "Check the day in Staff attendance (reference time and flags). If the "
     "shift or timetable was wrong, fix it and use Attendance rules → Recalculate for those days. "
     "If the reason is genuine, waive it in Late fine review."),
    ("Absences aren't shown as WOF.", "The month needs required days in Payroll → Month Setup. "
     "Today is never marked; the running month is marked up to yesterday."),
    ("A student is missing from the rank list.", "Their PRN didn't match: Test Portal → Needs "
     "review → Resolve and pick the student."),
    ("Someone sees a screen they shouldn't.", "Check their role in Users. Coordinator batches and "
     "Accounts grants are in Access Control."),
]
