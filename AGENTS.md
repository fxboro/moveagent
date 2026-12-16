# MoveAgent project instructions

<!-- postman-cli:installation:start -->
Postman CLI is installed on this device, and can be used for API Engineering work.
<!-- postman-cli:installation:end -->

## Frontend engineering standard

Apply this standard to all frontend work, including Next.js routes, React components,
Tailwind configuration, global CSS, forms, client-side logic and shared UI packages.

- Before implementation, read `.agents/skills/modern-web-guidance/SKILL.md`, search
  for the specific UI/platform pattern, and retrieve relevant guidance. Adapt it to
  Next.js and React while preserving SSR and hydration correctness.
- Use `.agents/skills/chrome-devtools/SKILL.md` for browser diagnostics,
  `.agents/skills/a11y-debugging/SKILL.md` for accessibility work, and
  `.agents/skills/debug-optimize-lcp/SKILL.md` for loading-performance issues.
  Follow the current session's tool restrictions; installation never overrides them.
- Keep MoveAgent's shared visual language: reuse the existing color, typography,
  spacing, border, focus and interaction tokens. Extend shared tokens/components
  rather than adding inconsistent one-off styles. Preserve branding unless asked.
- Prefer semantic HTML, native controls and progressive enhancement. Use Baseline
  Widely Available features by default. For newer features, check compatibility and
  add the documented fallback; do not assume Chrome-only support.
- Target WCAG 2.2 AA: keyboard access, visible focus, meaningful labels, appropriate
  contrast, accessible errors/status announcements, reduced motion and adequate
  touch targets. Dialogs need focus containment, Escape handling and focus restoration.
- Provide coherent loading, empty, error, disabled and success states. Preserve user
  input on failure; prevent duplicate submissions. Keep human approval gates intact.
- Validate affected flows at mobile and desktop widths, including narrow layouts,
  long text and zoom. Check console/network failures and accessibility behavior.
  Measure performance when the change affects loading or interaction latency.
- Run `npm run typecheck` and `npm run build` in `frontend` for substantive changes.
  Report actual browser/test evidence and any unverified limitations. Installed
  skills are guidance, not proof that existing screens meet these standards.
- Use synthetic candidate data for browser testing. Never load real candidate CVs
  into external inspection services. Keep development tools outside production bundles.

<API_TASKS>
Before responding to any non-trivial API engineering task — designing, implementing, mocking, testing, monitoring, documenting, or deploying an API or Postman Flow — read `postman/skills/api-builder/SKILL.md` and follow it. It is the default entry point for API work in this repository. Pure questions and trivial one-line edits do not need it.
</API_TASKS>
