# Learn Word Current Implementation Specs

These specs capture the current backend and frontend behavior so future changes can be checked against the existing contract.

## Specs

- [Backend API and Services](backend-api.md)
- [Frontend Behavior](frontend-behavior.md)
- [Learner Model v1](learner-model.md)
- [AI Coach (Epic 3A)](ai-coach.md)
- [Project Agents](../agents/README.md)

## Scope

The specs describe the current implementation in:

- backend repository: `LearnWord/LearnWord`
- frontend repository: `LearnWordWebApp/lw-app`

They are descriptive, not aspirational. Known gaps and quirks are documented as current behavior when they are visible in code.

Agent responsibilities are documented under `agents/`. The system analyst agent owns cross-spec consistency, specialist assignment, final test runs, and visual acceptance for changes that affect the user experience.

Agents should use the local Docker environment documented in `deploy/README.md` as the default build and verification surface. Sandbox-only checks are fallback diagnostics, not final acceptance, when Docker is available.


- [Private Coach diagnostics](coach-diagnostics.md)

## LearnWord server access

From the configured Mac, connect over SSH on port 22 using the local Codex key.

```bash
ssh -o IdentitiesOnly=yes -i ~/.ssh/lw_codex root@72.56.124.85
```

To verify access without a password prompt, run the following command. The expected output is `root` followed by `2010927-cl93018.twc1.net`.

```bash
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes -o ConnectTimeout=8 -i ~/.ssh/lw_codex root@72.56.124.85 'id -un && hostname'
```

The host key must already be trusted locally. Keep the private key outside the repository.
