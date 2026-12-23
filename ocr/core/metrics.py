"""Per-engine statistics for the active or most recent request."""
import logging
from threading import Lock
from time import perf_counter


class Metrics:
    def __init__(self):
        self.lock = Lock()
        self.state = {"status": "idle"}

    def start(self):
        with self.lock:
            self.started = perf_counter()
            self.values = {}
            self.state = dict(status="running", stage="opening", pages=[],
                              completed=0, tables=0, formulas=0)

    def page(self, number, last, stage):
        with self.lock:
            self.page_started = perf_counter()
            self.state.update(current_page=number, last_page=last, stage=stage)
            self.values = {}

    def stage(self, name, **values):
        with self.lock:
            self.state["stage"] = name
            self.values.update(values)

    def record(self):
        with self.lock:
            state = self.state
            row = dict(self.values, page=state["current_page"],
                       page_s=round(perf_counter() - self.page_started, 4))
            state["pages"].append(row)
            state["completed"] += 1
            state["tables"] += row["tables"]
            state["formulas"] += row["formulas"]
            state["stage"] = "page_done"
        logging.getLogger(__name__).info("OCR %s", row)

    def finish(self, status):
        with self.lock:
            self.state.update(status=status, elapsed_s=round(perf_counter() - self.started, 4))
            if status == "done":
                self.state["stage"] = "done"

    def snapshot(self):
        with self.lock:
            data = self.state.copy()
            if data["status"] == "idle":
                return data
            data["pages"] = list(data["pages"])
            if data["status"] == "running":
                now = perf_counter()
                data["elapsed_s"] = round(now - self.started, 4)
                if "current_page" in data:
                    data["current_page_s"] = round(now - self.page_started, 4)
            if data["completed"]:
                data["avg_page_s"] = round(sum(p["page_s"] for p in data["pages"]) / data["completed"], 4)
            return data
