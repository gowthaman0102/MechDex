> [Start here for Antigravity](docs/CODEX_FINAL_HANDOFF.md) · [Roadmap](docs/ANTIGRAVITY_ROADMAP.md). Current development transfer instructions supersede historical workflow and publication holds. Raw logs, machine launchers, screenshots and archives referenced below are owner-held evidence outside Git.

> **B01 update** - Use the [current API and setup guide](docs/B01.md) and the latest handoff. The text below records the earlier baseline. Its anonymous endpoints and configuration apply only to the historical prototype.

# MechDex | One chat per development phase

The existing STEP proof of concept has a working backend and interface. This package adds B00, a typed backend API contract. It leaves the original Phase 1 archive intact. Your next development step is **B01 in the backend chat**.

## Start the Codex agent

1. Extract the archive to a new folder on Windows. Open the inner MechDex folder containing compose.yaml in Codex. Keep this same working folder for all future chats. If you already have newer local work, keep that checkout and let Codex compare it with this package before merging.
2. Open the first chat and send this instruction.

> Read START_HERE.md, docs/HANDOFF.md and codex/prompts/01_Backend.md in full. Verify B00 against the current code, then implement B01 only. Run the tests, repair failures and return the mandatory execution log and updated handoff. Stay in the backend chat.

3. Review the log after each checkpoint. In the same chat send the continuation sentence returned by Codex. If the run stopped, resume that checkpoint before advancing. A requested change of scope should be recorded explicitly.
4. Open the next chat only after the current phase passes. Give Codex access to the same checkout. If chat cannot see it, attach the latest source ZIP excluding secrets, docs/HANDOFF.md and the latest execution log. A log alone cannot transfer source code.

| Chat | Prompt inside codex/prompts | Scope |
| --- | --- | --- |
| 1 | 01_Backend.md | B00 API contract, B01 accounts and project access, B02 occurrences and rules, B03 maintenance and installation, B04 review and reports |
| 2 | 02_Frontend.md | F01–F04 sessions, workspace, 3D inspection, comparisons, decisions and exports |
| 3 | 03_Theme_and_Motion.md | V01–V03 visual design, animation and accessibility |
| 4 | 04_AI.md | A01–A03 verified retrieval, inference and human review |
| 5 | 05_Supporting_Modules.md | S01–S04 drawing checks, quantities, drawing generation and structural comparison |
| 6 | 06_Verification.md | Q01–Q03 Windows installation, integration, evidence and demo packaging |

Each prompt is self-contained. You may paste it into Codex or point Codex at the file. Each invocation must produce a dated log and refresh docs/HANDOFF.md. Use docs/execution/INDEX.md to find earlier runs. No automatic monitoring runs between chats.

The original README describes setup. Keep the current app on loopback with trusted examples only until protected mode is implemented and verified.
