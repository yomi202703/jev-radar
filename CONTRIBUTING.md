# Contributing

1. Work on a branch through a PR.
2. One PR carries one piece of work.
3. The person who used AI is responsible for the change and reviews it themselves.
4. No secrets and no real data are committed.
5. `.agent-harness-check` is the one entry point of the checks that judge this repository's lanes, and a new check is added to that command, not run by a route of its own; the checks added to that command from outside the repository are agent-harness's harness-wide checks, which agent-harness runs after it in every repository.
