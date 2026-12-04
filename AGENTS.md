## Workflow for every task
1. git checkout main && git pull
2. git checkout -b agent/<short-task-name>
3. Make the change; run the tests and fix failures.
4. Commit with a clear message, then git push -u origin HEAD
5. gh pr create --fill
6. gh pr merge --auto --squash
Never commit to main directly.

## Issue tracking
- Every ticket in ticket-plan.json has a GitHub issue (labeled phase-0 through phase-8).
- PR bodies must reference the ticket issue ("Closes #N") so the issue auto-closes on merge.
