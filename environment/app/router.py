"""Road graph routing for the cold-chain courier service.

Fault model: a blocked edge must never appear in a returned path, an
unreachable destination must be reported as unreachable rather than
as a zero minute route, and repeated queries must return identical
results. The graph is immutable after construction, so routing is a
pure function of the start node, the destination node, and the
blocked edge set. That purity is what makes closure replay and
rollback safe: recomputing a route can never mutate state that an
earlier caller already observed.

Shortest paths use Dijkstra over an adjacency map with neighbours in
sorted order, so ties resolve deterministically. Travel minute
lookups are memoised per blocked set because planning asks for many
legs over the same graph.
"""

import heapq
import math


def edge_key(a, b):
    return (a, b) if a <= b else (b, a)


class Graph:
    """Undirected weighted road graph with deterministic shortest paths."""

    def __init__(self, edges):
        self._adjacency = {}
        self._edges = []
        for edge in edges:
            a, b, minutes = edge["a"], edge["b"], float(edge["minutes"])
            if minutes < 0:
                raise ValueError("edge minutes must be non-negative")
            self._edges.append({"a": a, "b": b, "minutes": minutes})
            self._adjacency.setdefault(a, []).append((b, minutes))
            self._adjacency.setdefault(b, []).append((a, minutes))
        for neighbours in self._adjacency.values():
            neighbours.sort()
        self._travel_cache = {}

    def nodes(self):
        return sorted(self._adjacency)

    def node_count(self):
        return len(self._adjacency)

    def edge_count(self):
        return len(self._edges)

    def edges(self):
        return [dict(edge) for edge in self._edges]

    def neighbours(self, node):
        return list(self._adjacency.get(node, []))

    def has_edge(self, a, b):
        return any(n == b for n, _w in self._adjacency.get(a, []))

    def shortest_path(self, start, dest, blocked_edges=()):
        """Return (minutes, path). Unreachable yields (inf, [])."""
        if start == dest:
            return 0.0, [start]
        blocked = {edge_key(a, b) for a, b in blocked_edges}
        dist = {start: 0.0}
        parent = {start: None}
        queue = [(0.0, start)]
        settled = set()
        while queue:
            minutes, node = heapq.heappop(queue)
            if node in settled:
                continue
            settled.add(node)
            if node == dest:
                break
            for neighbour, weight in self._adjacency.get(node, []):
                if edge_key(node, neighbour) in blocked:
                    continue
                candidate = minutes + weight
                if candidate < dist.get(neighbour, math.inf):
                    dist[neighbour] = candidate
                    parent[neighbour] = node
                    heapq.heappush(queue, (candidate, neighbour))
        if dest not in dist:
            return math.inf, []
        path = []
        cursor = dest
        while cursor is not None:
            path.append(cursor)
            cursor = parent[cursor]
        path.reverse()
        return dist[dest], path

    def travel_minutes(self, start, dest, blocked_edges=()):
        blocked = tuple(sorted(edge_key(a, b) for a, b in blocked_edges))
        cache_key = (start, dest, blocked)
        if cache_key not in self._travel_cache:
            minutes, _path = self.shortest_path(start, dest, blocked)
            self._travel_cache[cache_key] = minutes
        return self._travel_cache[cache_key]

    def route_legs(self, start, stops, blocked_edges=()):
        """Cumulative ETAs visiting each stop node in the given order."""
        legs = []
        cursor_node = start
        cursor_min = 0.0
        for stop in stops:
            cursor_min += self.travel_minutes(
                cursor_node, stop, blocked_edges
            )
            legs.append((stop, cursor_min))
            cursor_node = stop
        return legs

    def summary(self):
        return {
            "nodes": self.node_count(),
            "edges": self.edge_count(),
            "cached_legs": len(self._travel_cache),
        }
