# Samples

The planner takes arguments, not files. `contract.json` holds the three reference runs:

- sound (exit 0): pentest of api+network, 2 weeks, authorization reference and contact supplied
- flawed (exit 1): 3-day red team over four target types, no authorization reference or contact
- malformed (exit 2): unknown target and unreadable duration
