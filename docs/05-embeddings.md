# Vector embeddings

**Status: idea.** Recorded so it is not lost; not yet designed.

## The idea

Give every node a vector that reflects the graph's structure, so that things can be compared by how they are connected and not only by what they say.

## Two kinds of vector

| Kind | Built from | Good for |
|---|---|---|
| Content embedding | A node's name and description | Finding things that say similar things |
| Structural embedding | A node's links and neighbourhood | Finding things that sit in similar places |

The two can be combined per node.

## How it would fit the method

- **A listener.** Vectors are recomputed from the change stream or from snapshot bundles.
- **Derived, not logged.** A vector is computed from the graph, so it is stored beside the node and never enters the change log.
- **A writer that only proposes.** Suggestions such as "these two definitions look like the same thing" go through the write door as change sets that ask to wait for a person.

## A note on size

A trained neural network over the graph needs volume, which the data layer has and the top layer and the chat graph do not. At a few hundred or a few thousand nodes, content embeddings plus simple structural signals such as shared neighbours are the better starting point.

## Undecided

- Which graph this is for.
- What the vectors should be used to find or predict.
