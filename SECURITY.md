# Security policy

## Reporting a vulnerability

Please do not open a public issue for security problems. Report them privately, either:

- on GitHub: **Security → Report a vulnerability** in
  [noderings/langchain-noderings](https://github.com/noderings/langchain-noderings/security/advisories/new), or
- by email to **partners@noderings.com**,

with a description, steps to reproduce and the package version.

What happens next:

1. We acknowledge your report within **3 working days**.
2. We confirm the problem and tell you our assessment and planned fix within **10 working days**.
3. We fix it and release a new version, normally within **90 days** of your report, sooner for
   serious issues. We keep you updated along the way.
4. We publish a GitHub security advisory with the release and credit you, unless you ask us not
   to. Please keep the details private until then (coordinated disclosure).

## Supported versions

Security fixes are made for the latest minor release.

## Handling credentials and agent safety

The tools send your token only to the configured API endpoint (`https://api.noderings.com` by default), through
the official `noderings` SDK. The token is never part of tool output, error messages or logs, and no tool accepts
a password or a private key. Use a service account with only the permissions the agent needs, keep the toolkit
read-only unless the agent must make changes, and require human approval (`HumanInTheLoopMiddleware`) for agents
with write tools. Remember that a model can be steered by text it reads (prompt injection): the `confirm`
argument alone is not a substitute for a person approving each change.
