"""
Processes search; one coordinator thread collects and saves their messages.
"""

import copy
import multiprocessing
import os
import queue
import signal
import threading
import time
import traceback
from multiprocessing.queues import Queue
from multiprocessing.synchronize import Event
from pathlib import Path

from src.search import Search, SearchStopped, split_depth
from src.storage import RunStorage


class WorkerControl:
    """
    Connect a worker search to its message queue and shared control events.
    """
    def __init__(self, identifier: int, messages: Queue, stop: Event, running: Event) -> None:
        """
        Store communication channels and initialize worker counters.
        :param identifier: sequential worker number starting at 1, not the operating-system PID.
        :param messages: interprocess queue for results and status messages.
        :param stop: event set when cancellation is requested.
        :param running: event permitting work; cleared while paused.
        """
        self.identifier = identifier
        self.messages = messages
        self.stop = stop
        self.running = running
        self.last_report = 0
        self.task = None
        self.found = 0
        self.visited = 0
        self.parent = multiprocessing.parent_process()

    def report(self, state: str, force: bool = False) -> None:
        """
        Report worker status after half a second, or immediately when forced.
        Skip this diagnostic message if the queue is full so that reporting does not block the search.
        :param state: worker status text.
        :param force: perform the operation immediately rather than waiting for its usual interval.
        """
        if force or time.perf_counter() - self.last_report >= 0.5:
            record = (
                "status",
                self.identifier,
                {
                    "pid": os.getpid(),
                    "state": state,
                    "task": self.task,
                    "visited": self.visited,
                    "found": self.found
                }
            )
            try:
                self.messages.put_nowait(record)
                self.last_report = time.perf_counter()
            except queue.Full:
                pass

    def checkpoint(self, visited: int) -> None:
        """
        Check cancellation and parent liveness; wait for resume while paused.
        Raise SearchStopped on cancellation to leave nested search calls.
        :param visited: number of examined teams.
        :raises: SearchStopped - cancellation is requested or the parent process has exited.
        """
        self.visited = visited
        if self.stop.is_set() or (self.parent is not None and not self.parent.is_alive()):
            raise SearchStopped()

        while not self.running.wait(0.1):
            self.report("paused")

            if self.stop.is_set() or (self.parent is not None and not self.parent.is_alive()):
                raise SearchStopped()

        if self.task is not None:
            self.report("searching")
        else:
            self.report("waiting")

    def send(self, message: tuple) -> None:
        """
        Deliver a required message while checking control events as the queue fills.
        :param message: message containing its kind, worker number and payload.
        :raises: SearchStopped - cancellation is requested or the parent exits while waiting to send.
        """
        while True:
            self.checkpoint(self.visited)
            try:
                self.messages.put(message, timeout=0.1)
                return
            except queue.Full:
                continue


def worker_main(identifier: int, config: dict, tasks: Queue, messages: Queue, stop: Event, running: Event) -> None:
    """
    Run search tasks in a separate process and send results to the coordinator.
    None marks the end of tasks. Unexpected exceptions are sent as diagnostic messages.
    :param identifier: sequential worker number starting at 1, not the operating-system PID.
    :param config: validated run configuration.
    :param tasks: interprocess queue of search tasks.
    :param messages: interprocess queue for results and status messages.
    :param stop: event set when cancellation is requested.
    :param running: event permitting work; cleared while paused.
    """
    signal.signal(signal.SIGINT, signal.SIG_IGN)

    control = WorkerControl(identifier, messages, stop, running)
    search = Search(config, control.checkpoint)
    try:
        control.report("started", force=True)
        while True:
            control.checkpoint(search.visited)
            try:
                task = tasks.get(timeout=0.1)
            except queue.Empty:
                continue
            if task is None:
                control.send(("done", identifier, {"visited": search.visited, "found": control.found}))
                return

            control.task = task[0]
            prefix = task[1]

            control.report("searching", force=True)
            for schedule in search.solutions(prefix):
                control.send(("result", identifier, schedule))
                control.found += 1
            control.task = None
    except SearchStopped:
        return
    except Exception:
        try:
            control.send(("error", identifier, traceback.format_exc()))
        except SearchStopped:
            pass
    finally:
        if stop.is_set():
            messages.cancel_join_thread()


class Planner:
    """
    Manage one run, including workers, queues, helper threads and shared state.
    """
    def __init__(self) -> None:
        """
        Initialize the planner without starting any computation.
        """
        self.context = multiprocessing.get_context("spawn")
        self.lock = threading.Lock()

        self.thread = None
        self.processes = []
        self.storage = None

        self.phase = "idle"
        self.reason = ""
        self.error = ""

        self.count = 0
        self.preview = []
        self.worker_states = {}

        self.config = None
        self.started = None
        self.ended = None

        self.feeder_error = ""
        self.tasks_sent = 0
        self.actions = queue.Queue()

    def active(self) -> bool:
        """
        Return whether the coordinator thread is alive, including run cleanup.
        :returns: True while the coordinator is alive.
        """
        return self.thread is not None and self.thread.is_alive()

    def start(self, config: dict, output: str | Path) -> None:
        """
        Create files, queues, worker processes and helper threads for a new run.
        The configuration must already be validated. Starting another active run is not allowed.
        :param config: validated run configuration.
        :param output: parent output directory for new runs.
        :raises: ValueError - a run is already active.
        :raises: OSError - output storage or process communication resources cannot be created.
        :raises: RuntimeError - a worker or helper thread cannot be started.
        """
        if self.active():
            raise ValueError("Vypocet jiz bezi. Nejprve jej zastavte.")
        new_config = copy.deepcopy(config)
        new_storage = RunStorage(output, new_config)

        self.config = new_config
        self.storage = new_storage
        self.tasks = None
        self.messages = None
        self.stop = None
        self.running = None

        self.processes = []

        self.phase = "running"
        self.reason = ""
        self.error = ""

        self.count = 0
        self.preview = []
        self.worker_states = {}

        self.feeder_error = ""
        self.tasks_sent = 0
        self.actions = queue.Queue()

        self.started = time.perf_counter()
        self.ended = None

        try:
            self.tasks = self.context.Queue(maxsize=config["processes"] * 2)
            self.messages = self.context.Queue(maxsize=64)
            self.stop = self.context.Event()
            self.running = self.context.Event()
            self.running.set()

            for number in range(config["processes"]):
                process = self.context.Process(
                    target=worker_main,
                    args=(
                        number + 1,
                        self.config,
                        self.tasks,
                        self.messages,
                        self.stop,
                        self.running
                    ),
                    name=f"search-{number + 1}",
                    daemon=True
                )
                process.start()
                self.processes.append(process)
                self.worker_states[number + 1] = {
                    "pid": process.pid,
                    "state": "starting",
                    "task": None,
                    "visited": 0,
                    "found": 0,
                    "accepted": 0
                }
                self.storage.log("worker_start", {"worker": number + 1, "pid": process.pid})

            self.feeder = threading.Thread(target=self.feed_tasks, name="task-producer", daemon=True)
            self.thread = threading.Thread(target=self.coordinate, name="coordinator", daemon=True)
            self.feeder.start()
            self.thread.start()
        except Exception as error:
            if self.stop is not None:
                self.stop.set()
            if self.running is not None:
                self.running.set()
            self.finish_processes()
            self.close_queues()
            self.storage.close()
            self.phase = "error"
            self.error = str(error)
            raise

    def feed_checkpoint(self, _visited: int) -> None:
        """
        Check pause and cancellation for the task producer.
        The unused _visited parameter preserves the shared search callback signature.
        :param _visited: Unused count required by the search callback signature.
        :raises: SearchStopped - cancellation is requested while producing tasks.
        """
        if self.stop.is_set():
            raise SearchStopped()

        while True:
            if self.running.wait(timeout=0.1):
                break
            if self.stop.is_set():
                raise SearchStopped()

    def put_task(self, task: tuple | None) -> None:
        """
        Enqueue a task or end marker while checking cancellation during waits.
        :param task: a (task_number, schedule_prefix) tuple, or None to end a worker task loop.
        :raises: SearchStopped - cancellation is requested while waiting to enqueue a task.
        """
        while True:
            self.feed_checkpoint(0)
            try:
                self.tasks.put(task, timeout=0.1)
                return
            except queue.Full:
                continue

    def feed_tasks(self) -> None:
        """
        Generate disjoint schedule prefixes and pass them to worker processes.
        """
        try:
            search = Search(self.config, self.feed_checkpoint)

            depth = split_depth(self.config)
            prefixes = search.walk(depth)

            number = 1

            for prefix in prefixes:
                self.put_task((number, prefix))

                with self.lock:
                    self.tasks_sent = number

                number += 1

            for process in self.processes:
                self.put_task(None)

        except SearchStopped:
            pass
        except Exception:
            with self.lock:
                self.feeder_error = traceback.format_exc()

    def request_stop(self, reason: str = "stopped") -> None:
        """
        Request termination of the active run and wake paused workers.
        :param reason: stop reason recorded in the state and log.
        """
        if self.active():
            with self.lock:
                if not self.reason:
                    self.reason = reason
            self.stop.set()
            self.running.set()

    def pause(self) -> None:
        """
        Request a pause for the producer and workers while preserving search progress.
        :raises: ValueError - no active run exists or cancellation has already been requested.
        """
        if not self.active() or self.stop.is_set():
            raise ValueError("Neni aktivni vypocet.")
        self.running.clear()
        with self.lock:
            self.phase = "paused"
        self.actions.put("pause")

    def resume(self) -> None:
        """
        Allow the active search to continue after a pause.
        :raises: ValueError - no active run exists or cancellation has already been requested.
        """
        if not self.active() or self.stop.is_set():
            raise ValueError("Neni aktivni vypocet.")
        self.running.set()
        with self.lock:
            self.phase = "running"
        self.actions.put("resume")

    def snapshot(self) -> dict:
        """
        Return an independent state snapshot while holding the shared-state lock.
        :returns: a copy of the state and a limited result preview.
        """
        with self.lock:
            if self.ended is not None:
                now = self.ended
            else:
                now = time.perf_counter()
            if self.started is not None:
                elapsed = now - self.started
            else:
                elapsed = 0
            if self.storage is not None:
                directory = str(self.storage.directory)
            else:
                directory = ""
            return {
                "state": self.phase,
                "reason": self.reason,
                "error": self.error,
                "count": self.count,
                "elapsed": elapsed,
                "tasks_sent": self.tasks_sent,
                "workers": copy.deepcopy(self.worker_states),
                "directory": directory,
                "preview": copy.deepcopy(self.preview)
            }

    def handle_message(self, message: tuple, done: set[int]) -> None:
        """
        Handle a worker result, status, completion or error message.
        Only the coordinator saves results and increases the total count, never exceeding limit N.
        :param message: a (kind, worker_number, payload) tuple received from a worker.
        :param done: mutable set updated when another worker confirms completion.
        :raises: RuntimeError - a worker reports an unexpected error.
        :raises: OSError - a result or diagnostic record cannot be saved.
        """
        kind, identifier, data = message

        if kind == "result":
            limit_mode = self.config["mode"] == "limit"
            if limit_mode:
                if self.count >= self.config["limit"]:
                    return

            self.storage.save_result(self.count + 1, data)

            with self.lock:
                self.count += 1
                self.worker_states[identifier]["accepted"] += 1

                if len(self.preview) < 3:
                    self.preview.append(data)

            if limit_mode:
                if self.count == self.config["limit"]:
                    self.request_stop("limit")

        elif kind == "status":
            with self.lock:
                accepted = self.worker_states[identifier]["accepted"]

                new_state = dict(data)
                new_state["accepted"] = accepted

                self.worker_states[identifier] = new_state

            details = {"worker": identifier}
            details.update(data)
            self.storage.log("worker_status", details)

        elif kind == "done":
            done.add(identifier)

            with self.lock:
                previous = self.worker_states.get(identifier, {})
                new_state = dict(previous)
                new_state["state"] = "done"
                new_state.update(data)

                self.worker_states[identifier] = new_state

            details = {"worker": identifier}
            details.update(data)
            self.storage.log("worker_done", details)

        elif kind == "error":
            raise RuntimeError(f"Pracovnik {identifier} selhal:\n{data}")

    def coordinate(self) -> None:
        """
        Collect messages, check timeout and failures, then clean up the run.
        Declare the search complete only after every worker sends done. Failures produce an incomplete outcome.
        """
        done = set()
        dead_since = {}
        completed = False

        try:
            while not self.stop.is_set():
                if self.config["mode"] == "timeout":
                    elapsed = time.perf_counter() - self.started
                    timeout = self.config["timeout_seconds"]

                    if elapsed >= timeout:
                        self.request_stop("timeout")
                        break

                while True:
                    try:
                        action = self.actions.get_nowait()
                    except queue.Empty:
                        break
                    self.storage.log(action, {"pid": os.getpid(), "thread": "main"})

                if self.feeder_error:
                    raise RuntimeError("Producent uloh selhal:\n" + self.feeder_error)

                try:
                    message = self.messages.get(timeout=0.05)
                    self.handle_message(message, done)
                except queue.Empty:
                    pass
                self.storage.sync()

                if len(done) == len(self.processes):
                    completed = True
                    with self.lock:
                        self.reason = "complete"
                    break

                for number, process in enumerate(self.processes, start=1):
                    if process.exitcode is None:
                        continue
                    if number in done:
                        continue
                    if number not in dead_since:
                        dead_since[number] = time.perf_counter()
                    dead_duration = time.perf_counter() - dead_since[number]
                    if process.exitcode != 0 or dead_duration > 2:
                        raise RuntimeError(
                            f"Pracovnik {number} skoncil bez potvrzeni, "
                            f"kod {process.exitcode}."
                        )

        except Exception as error:
            with self.lock:
                self.error = str(error)
                self.reason = "error"
        finally:
            self.stop.set()
            self.running.set()
            self.finish_processes()

            if hasattr(self, "feeder"):
                self.feeder.join(timeout=2)

            with self.lock:
                self.ended = time.perf_counter()
                if self.error:
                    self.phase = "error"
                elif self.reason:
                    self.phase = self.reason
                else:
                    self.phase = "stopped"
                for state in self.worker_states.values():
                    if state["state"] != "done":
                        state["state"] = "stopped"

            summary = self.snapshot()
            summary.pop("preview")
            summary["complete"] = completed and not self.error

            try:
                self.storage.finish(summary)
            except OSError as error:
                with self.lock:
                    self.error = f"Chyba zapisu: {error}. Vysledky nemusi byt uplne ulozeny."
                    self.phase = "error"
                    self.reason = "error"

            close_errors = self.storage.close()
            if close_errors:
                with self.lock:
                    self.phase = "error"
                    self.reason = "error"
                    self.error = "Chyba uzavreni souboru: " + str(close_errors[0])
            self.close_queues()

    def finish_processes(self) -> None:
        """
        Wait for worker exits, then forcibly stop remaining processes using shared deadlines.
        """
        deadline = time.perf_counter() + 2

        for process in self.processes:
            remaining = max(0, deadline - time.perf_counter())
            process.join(timeout=remaining)

        for process in self.processes:
            if process.is_alive():
                process.terminate()

        deadline = time.perf_counter() + 1

        for process in self.processes:
            remaining = max(0, deadline - time.perf_counter())
            process.join(timeout=remaining)

        for process in self.processes:
            if process.is_alive():
                process.kill()

        deadline = time.perf_counter() + 1

        for process in self.processes:
            remaining = max(0, deadline - time.perf_counter())
            process.join(timeout=remaining)

    def close_queues(self) -> None:
        """
        Close queues without waiting for readers that may already have stopped.
        """
        for channel in (self.tasks, self.messages):
            if channel is not None:
                channel.cancel_join_thread()
                channel.close()

    def wait(self, timeout: float | None = None) -> None:
        """
        Wait for the coordinator for at most timeout seconds; None waits indefinitely.
        :param timeout: maximum wait in seconds; None waits indefinitely.
        """
        if self.thread is not None:
            self.thread.join(timeout)

    def close(self) -> bool:
        """
        Stop the application and return whether the coordinator finished in time.
        False means the workers were stopped but writing has not finished, so saved files require inspection.
        :returns: True if the coordinator has finished, otherwise False.
        """
        self.request_stop("exit")
        self.wait(8)
        if self.active():
            self.finish_processes()
            return False
        return True
