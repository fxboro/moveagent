# Frontend agent tooling

Official sources:
- https://github.com/GoogleChrome/modern-web-guidance
- https://github.com/ChromeDevTools/chrome-devtools-mcp

Project skills live in `.agents/skills`. The root `AGENTS.md` applies the shared
UI/UX and verification standard to the entire frontend stack.

Developer packages are pinned in `tools/frontend-agents/package.json` with an npm
lockfile: Modern Web Guidance 1.0.3 and Chrome DevTools MCP 1.15.0. Install on another
checkout with `npm ci` in that directory. The DevTools skills are synchronized with
the installed package. Keep them synchronized when upgrading the package.

From that directory, use `npm run guidance -- search "accessible modal dialog"`
and `npm run guidance -- retrieve dialog` to look up relevant guidance. The skill
also supports its documented `npx.cmd` workflow.

Codex configuration is in `.codex/config.toml`. Its Windows path points to this
checkout (`C:/Developments/moveagent`); update that path if the project moves.

Modern Web Guidance provides implementation guidance. Chrome DevTools MCP provides
runtime diagnostics; its companion skills cover accessibility and loading performance.
The MCP configuration uses an isolated browser, disables usage statistics and CrUX
requests, and does not attach to your everyday signed-in browser profile.

Start a new Codex turn to discover installed skills. Reload/reopen the project if
the new MCP server is not listed. Project-local MCP configuration may require the
workspace to be trusted by the host. A server configuration file alone does not
establish that a running chat has connected to it.

Use the browser tools permitted by the active session. Do not circumvent host tool
restrictions by invoking another browser driver or shell-based automation.

This setup establishes standards for future changes. It does not automatically
refactor the existing application or certify WCAG compliance or Core Web Vitals.
