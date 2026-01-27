# Job Hunter Project

This workspace contains tools and guidelines for building high-quality web applications, specifically focusing on React and Next.js performance, design excellence, and seamless deployment.

## Available Skills

The following skills are available in this workspace:

- **vercel-react-best-practices**: React and Next.js performance optimization guidelines from Vercel Engineering.
- **web-design-guidelines**: UI/UX and accessibility review guidelines.
- **vercel-deploy**: Deploy applications and websites to Vercel instantly.

## Development Standards



- Follow React and Next.js best practices as defined in the `vercel-react-best-practices` skill.

- Ensure UI components adhere to the `web-design-guidelines`.

- Use TypeScript for all new components (if UI is added).
- Use `line_buffering=True` for all scripts using UTF-8 TextIOWrapper to ensure real-time log output.
- All high-value job data must be synchronized to SQLite `job_hunter.db` before Phase 4.
- Use `requirements.txt` for dependency management.



## Gemini Agent Specific Rules



- **Documentation Maintenance**: Every time a major function is implemented, or a new tool script is created/modified, the agent MUST update `README.md` to reflect the current project structure, usage instructions, and variable adjustment methods.

- **Environment**: Always operate within the `gemini-agent` virtual environment.

- **Encoding**: For win32 systems, prioritize UTF-8 compatibility in all scripts and outputs.
