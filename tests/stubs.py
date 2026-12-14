"""Test doubles shared across test modules."""


class StubRetriever:
    """Returns fixed passages and records the queries it received."""

    def __init__(self, passages):
        self.passages, self.queries, self.chunks = passages, [], []

    def search(self, query, query_pt="", k=5):
        self.queries.append((query, query_pt))
        return self.passages
