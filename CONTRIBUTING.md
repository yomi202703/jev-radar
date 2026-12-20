# Contributing

1. Work on a branch through a PR.
2. One PR carries one piece of work.
3. The person who used AI is responsible for the change and reviews it themselves.
4. No secrets and no real data are committed.
5. `.agent-harness-check` is the one entry point of the checks that judge this repository's lanes, and a new check is added to that command, not run by a route of its own; the one check added to it from outside the repository is the comment gate, which agent-harness runs after that command in every repository.
