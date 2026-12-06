"""Simulated clock + tiny scheduler. Time only moves when we say so, so replays are repeatable."""
from datetime import datetime


def parse(ts):
    return datetime.fromisoformat(ts)


class SimClock:
    def __init__(self, start):
        self.now = parse(start)
        self.jobs = []  # (due_at, job_id, callback)

    def schedule(self, due_at, job_id, callback):
        self.jobs.append((due_at, job_id, callback))

    def cancel(self, job_id):
        before = len(self.jobs)
        self.jobs = [j for j in self.jobs if j[1] != job_id]
        return before != len(self.jobs)

    def has(self, job_id):
        return any(j[1] == job_id for j in self.jobs)

    def advance_to(self, target):
        """Move time forward, firing due jobs in order at their own due time."""
        target = parse(target) if isinstance(target, str) else target
        while True:
            due = sorted((j for j in self.jobs if j[0] <= target), key=lambda j: j[0])
            if not due:
                break
            job = due[0]
            self.jobs.remove(job)
            self.now = max(self.now, job[0])
            job[2]()
        self.now = max(self.now, target)
