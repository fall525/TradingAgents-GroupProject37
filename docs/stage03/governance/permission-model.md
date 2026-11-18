# Stage 3 Permission Model

The declared payload is listed in file-manifest.json. Source owners review the integration scope and applicable shared permissions.

| Role | Read scope | Write scope |
| --- | --- | --- |
| Plan | Stage 3 specifications, shared contracts and integration evidence | Assigned architecture and scope documents |
| Build | Approved scope, interfaces and verifier reports | Source paths assigned in the reviewed manifest |
| Tester | Approved requirements and interface specifications | Assigned offline acceptance tests |
| Verify | Declared source, tests, documents and baseline contracts | Isolated verification records outside submitted source |
| Human owner and reviewer | Change scope and supporting evidence | Approval and course records within their authority |

Source changes include the Stage 3 modules and narrow shared quality, portfolio, memory and runtime repairs. They require their respective source-owner review. Public interfaces and ownership are retained. The producer remains the only quality-channel owner, and the manager remains the final advisory-decision writer.

Planning, implementation, testing and verification have distinct responsibilities.
The checked-in file-permission rules retain the original Stage 1 scope. The
Stage 3 assignments and shared-file access still require source-owner review;
the manifest alone does not establish complete role-specific permissions or
hooks for Stage 3. The team must verify those controls separately and retain
the applicable human approval gates.

Credentials, external account transactions, remote repository writes, history rewriting and broker execution remain outside module build authority. The existing CI workflow retains its repository permissions. Required branch protection and human release review are checked separately on the real repository.
