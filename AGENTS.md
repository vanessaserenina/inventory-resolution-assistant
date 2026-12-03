## Git and Codex workflow

- Start from a clean, current `main` and create a focused `dev/` branch for each phase. Inspect existing changes before switching branches.
- Before sharing changes, review Git status and the diff. Exclude .env files, secrets and credentials.
- Use local Codex for immediate local edits. Use Codex Cloud for heavier builds and tests or work while the laptop is off.
- Point Cloud at the intended pushed branch. Keep unfinished work on the development branch so main stays stable.
- In a fresh Cloud environment, install dependencies and run baseline tests without editing source. Report results, then make scoped edits and rerun relevant tests.
- Keep the frozen benchmark intact. Use development fixtures for implementation and regression checks.
- Commit related changes together using Conventional Commits. Review the final diff before opening a PR or merging.
