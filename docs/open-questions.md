# Open questions

## Record format

- Do data types keep their vault name as their ID, such as `type:hub_customer`?
- Who decides when an object's owner is a team, or has left?
- Can a retired object be brought back, or is it always replaced by a new one?

## Three-layer graph

- Do owners and harvesters write the systems layer through the write door, or is it loaded straight from config the way the vault loads the data layer?
- How should data be processed from the BigQuery SQL in the dbt data vault to the Spanner graph? A preferred approach was mentioned but not yet described.

## Chat graph

- Where does it live?
- Does it cover one line of work or every chat?

## Vector embeddings

- Which graph are they for?
- What should they be used to find or predict?

## Optional

- Tamper evidence: should each change set store a fingerprint of the one before it, so the log can be proven intact? Only worth adding if that proof is ever needed.
