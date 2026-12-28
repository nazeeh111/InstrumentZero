"""Run policies on participant machines. Only action names and predictions cross the wire."""

from __future__ import annotations

import time
from functools import partial

from .inference import infer
from .policies import choose
from .scoring import prediction
from .transport import remote


class Client:
    def __init__(self, ticket, *, url=None, transport=None):
        if (url is None) == (transport is None):
            raise ValueError("Provide one service origin or a local connection.")
        self._send = partial(remote, url) if url is not None else transport
        self._ticket = ticket

    def send(self, op, **fields):
        return self.command({"op": op, **fields})

    def command(self, command):
        return self._send(self._ticket, command)

    def status(self):
        return self.send("status")

    def request(self, action, key):
        return self.send("request", key=key, action=action)

    def lookup(self, key):
        return self.send("lookup", key=key)

    def cancel(self, key):
        return self.send("cancel", key=key)

    def finish(self, submission):
        return self.send("finish", submission=submission)

    def play(self, decide, *, wait_s=0):
        """Call decide(records, choices) locally. Return when closed or supervision is needed.

        A policy returns a setting name or its four-field submission. Polling
        reads only. Resume always begins with authoritative durable state.
        """
        state = self.status()
        until = time.monotonic() + wait_s
        while state["status"] == "active":
            if state["pending"]:
                if state["pending"]["status"] == "uncertain" or time.monotonic() >= until:
                    return state
                time.sleep(min(1.0, max(0.0, until - time.monotonic())))
                state = self.status()
                continue
            choices = [a["id"] for a in state["actions"] if a["available"]]
            answer = decide(state["records"], choices)
            if isinstance(answer, dict):
                return self.finish(answer)
            if answer not in choices:
                raise ValueError("Your policy requested an unavailable measurement.")
            # Counter is durable and includes cancelled or discarded attempts.
            key = f"step-{state['attempts'] + 1}"
            updated = self.request(answer, key)
            if updated["attempts"] <= state["attempts"]:
                raise ValueError("Request key already used. Inspect the stored action before continuing.")
            state = updated
        return state


def policy(name):
    if name == "decay":
        from .decay import decide

        return decide

    if name == "bracket":
        from .bracket import decide

        return decide

    def decide(records, choices):
        action, _ = choose(records, choices, name)
        return action or prediction(infer(records).estimate())

    return decide
