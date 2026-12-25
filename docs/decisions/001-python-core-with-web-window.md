# 001: Python core with a web-based window

**Status:** Accepted, 2026-12-25

**Context.** RT needs deep Windows control, speech in three languages, and a highly
animated window. The first PC has integrated graphics, 15 GB of RAM and no Rust.

**Decision.** One Python process does the work. A React window, shown with pywebview,
displays events from it over a local connection.

**Rejected**
- *Electron:* adds a second runtime and a bundled browser when Windows already has WebView2.
- *Tauri:* small and fast, but needs Rust, and the speech and control code would still be Python.
- *Python-only window (Qt):* one language, but harder to reach the planned visual quality.

**Result.** RT works with the window hidden. The local connection must be locked down
(PLAN.md, section 4, rule 6), because any website could otherwise try to reach it.
