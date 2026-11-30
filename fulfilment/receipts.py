from dataclasses import dataclass

from fulfilment.eligibility import evaluate_claim
from fulfilment.packages import build_package
from fulfilment.register import StoredReceipt
from fulfilment.rescues import build_rescue_package, decide_claim


@dataclass(frozen=True)
class ClaimResult:
    claim_id: str
    sheet_id: str
    state: str
    receipt: StoredReceipt | None
    reason: str | None = None

    @classmethod
    def from_record(cls, request, receipt, reason=None):
        return cls(request.claim_id, request.sheet_id, 'issued' if receipt else 'waiting', receipt, reason)


def issue_or_replay(register, ledger, request, read_source, clock, checkpoint=None, rescue_store=None):
    with register.transaction() as connection:
        opened = register.open_claim(connection, request)
        receipt = opened
        reason = None
        if receipt is None:
            receipt = register.find_for_sheet(connection, request.sheet_id)
            if receipt is None:
                registration, release = read_source(request.sheet_id)
                eligibility = evaluate_claim(connection, ledger, request.sheet_id)
                decision = None
                if rescue_store is not None:
                    decision = decide_claim(connection, rescue_store, ledger, request.sheet_id, eligibility.received)
                if decision is not None and decision.rescue is not None:
                    if decision.ready:
                        package = build_rescue_package(
                            registration, release, eligibility.received, decision.rescue
                        )
                        receipt = register.save_first_receipt(connection, request, package, clock())
                        rescue_store.mark_card_issued(
                            connection, decision.rescue.rescue.donor_occurrence_id,
                            request.sheet_id, receipt.receipt_id,
                        )
                    else:
                        reason = decision.reason
                elif eligibility.ready:
                    package = build_package(registration, release, eligibility)
                    receipt = register.save_first_receipt(connection, request, package, clock())
                    if rescue_store is not None:
                        donor_card = eligibility.received.pieces.get('card')
                        if donor_card is not None:
                            donor_rescue = rescue_store.for_card(connection, donor_card.occurrence_id)
                            if donor_rescue is not None and \
                                    rescue_store.issued_card(connection, donor_card.occurrence_id) is None:
                                # Under first_issue the ordinary set signed the physical card first.
                                rescue_store.mark_card_issued(
                                    connection, donor_card.occurrence_id,
                                    request.sheet_id, receipt.receipt_id,
                                )
                if reason is not None:
                    register.record_waiting_reason(connection, request.claim_id, reason)
            if receipt is not None:
                register.link_claim(connection, request, receipt)
        result = ClaimResult.from_record(request, receipt, reason)
        if checkpoint is not None:
            checkpoint('before_commit')
    if checkpoint is not None:
        checkpoint('after_commit')
    return result
