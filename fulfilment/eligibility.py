from dataclasses import dataclass

from receiving.sets import ReceivedSet, read_received_set


@dataclass(frozen=True)
class ClaimEligibility:
    ready: bool
    received: ReceivedSet


def evaluate_claim(connection, ledger, sheet_id):
    received = read_received_set(connection, ledger, sheet_id)
    return ClaimEligibility(received.state == 'ready', received)
