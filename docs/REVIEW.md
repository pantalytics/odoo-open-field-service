# Worksheets in Open Field Service

Written by an AI agent of Pantalytics, not reviewed by a human.

Repository odoo-open-field-service, branch `claude/parity-worksheets`, commit e4dccf4. It starts from `19.0` (4905ddd), the released code; `main` there holds only a first README. No pull request made.

**What is there**
- New module `pan_field_service_worksheet` 19.0.1.0.0: the office makes a worksheet, the technician fills it in on the phone, it is on the customer's report. Design and known limits in docs/WORKSHEETS.md.
- `pan_field_service` 19.0.1.8.5 (released: 1.8.4). What changes for its users is in the README.

**What ran** (on e4dccf4; tools/ci_test.sh ran twice, by the builder and again on a clean copy)
- tools/ci_test.sh: alone 338 tests, with the other modules 369, worksheets 69, 0 failed; update, two people at once and uninstall ok.
- Browser scripts: engineer 56, signature 35, worksheets 44, worksheet trouble 88, 0 failed. Planner 27 passed, 1 failed: P17 also fails on the released code, as this helpdesk version requires a ticket description. After these only one test expectation changed.
- 3 review rounds. Round 3 found no high and 4 medium, all fixed. No fresh reviewer after these last fixes.

**Two bugs in the released version**
1. The connection goes while the customer signs: the signature is lost. Smallest separate fix: 1483734. It applies on 4905ddd and was tested there. It needs the version raised to 1.8.5, and then this branch to 1.8.6.
2. A name typed after the signature was saved is lost. Fixed in b6cc2ea, not tried alone on 4905ddd.

**Not proven:** a real iPhone or Android, a real HEIC photo, a real Enterprise database, the load script.

**Known, low:** typing is slow with 60 or more questions; text typed in the instant of leaving during a conflict can be lost (read in the code, not seen).

**To decide**
1. Release the signature fix by itself, before the worksheets?
2. The repository's CLAUDE.md says Enterprise code may be read, against the rule. Nobody read any. May that sentence go?
3. Choices that can be overruled: one photo per question; a changed template reaches planned orders where nothing is filled in; unsaved text stays 7 days, unencrypted, in the phone's browser and goes when somebody else logs in.

**Why this is a file:** the session that built this could not message the session that merges: `send_message` was refused with `elevated_session_untrusted_device`.
