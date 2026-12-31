# Agent handoffs

Read entries in reverse filename order. For each increment, add a separate
`YYYYMMDDTHHMMSSZ-short-topic.md` file using UTC. Include the milestone,
what changed, how to reproduce checks, results, open dependencies and next
work with relevant paths. Identify any work already in progress.
Use `git log -1 -- changelog/<filename>` to find the matching commit.

For parallel work, check newer entries on main before merging. Record any
change to shared interfaces in the same commit as the code.
