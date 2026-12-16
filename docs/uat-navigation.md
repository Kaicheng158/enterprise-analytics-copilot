# Workspace UAT · Navigation and language

## English input checkpoint

N1 routes English and Chinese requests through the same signed monthly and regional plans. The interface language never replaces the question in the idempotency or confirmation binding. The API supplies both month labels for confirmation and a bounded reason for regional refusals. Clients can render those fields without translating the dataset or parsing a server sentence.

- Direct example — “How did sales change month over month?”
- Confirmation example — “Show the sales trend for all months.”
- Follow-up example — “Which region dragged down sales?”
- Exclusions, profit, unsupported dates and causal requests remain outside scope. This is a bounded grammar, with no claim of general English understanding.

The new English tests were initially 1/4. After implementation, `analytics-agent-env/bin/python -B -m unittest tests.test_workspace_english tests.test_regional tests.test_monthly_brief` passed 22/22. The isolated regional database gate passed 16/16 and offline discovery passed 960/960. The browser gate is separate.
