# Development rules
Work one GU task at a time. Preserve working features and user data; add regression tests.
Keep business logic independent of Qt. Run long operations outside the GUI thread.
Never use shell=True, run untrusted executables without confirmation, or perform privileged
operations, driver changes, deletion of games/saves, or system changes without permission.
Do not claim tests passed unless executed; document limitations. No automatic DRM bypass.
Keep roadmap, architecture, changelog and task status current. Use feature branches and PRs.
