from dataclasses import dataclass

from fulfilment.eligibility import evaluate_claim
from fulfilment.packages import build_package
from fulfilment.register import StoredReceipt


@dataclass(frozen=True)
class ClaimResult:
    claim_id: str
    sheet_id: str
    state: str
    receipt: StoredReceipt | None

    @classmethod
    def from_record(cls, request, receipt):
        return cls(request.claim_id, request.sheet_id, 'issued' if receipt else 'waiting', receipt)


def issue_or_replay(register, ledger, request, read_source, clock, checkpoint=None):
    with register.transaction() as connection:
        receipt = register.open_claim(connection, request)
        if receipt is None:
            receipt = register.find_for_sheet(connection, request.sheet_id)
            if receipt is None:
                registration, release = read_source(request.sheet_id)
                eligibility = evaluate_claim(connection, ledger, request.sheet_id)
                if eligibility.ready:
                    package = build_package(registration, release, eligibility)
                    receipt = register.save_first_receipt(connection, request, package, clock())
            if receipt is not None:
                register.link_claim(connection, request, receipt)
        result = ClaimResult.from_record(request, receipt)
        if checkpoint is not None:
            checkpoint('before_commit')
    if checkpoint is not None:
        checkpoint('after_commit')
    return result
