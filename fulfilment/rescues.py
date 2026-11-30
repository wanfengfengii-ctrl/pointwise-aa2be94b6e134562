from dataclasses import dataclass

from desk_common import DeskError
from fulfilment.packages import PackagePiece, PackageSnapshot
from fulfilment.rescue_store import RescueRecord
from receiving.ledger import ReceivedPiece


@dataclass(frozen=True)
class RescueRequest:
    request_id: str
    retirement_id: str
    donor_receipt_id: str


# Returned on POST /claims when the transfer policy denies a sheet its card.
DONOR_RESERVED_REASON = 'rescue_card_reserved_by_registration'
RECIPIENT_LOST_FIRST_ISSUE_REASON = 'rescue_card_lost_first_issue'
DONOR_CARD_ISSUED_REASON = 'rescue_card_issued_to_recipient'


@dataclass(frozen=True)
class RescueContext:
    rescue: RescueRecord
    donor_piece: ReceivedPiece
    issued_to: str | None


@dataclass(frozen=True)
class ClaimDecision:
    ready: bool
    reason: str | None
    rescue: RescueContext | None


def read_rescue_context(connection, store, ledger, sheet_id):
    rescue = store.for_recipient(connection, sheet_id)
    if rescue is None:
        return None
    donor_piece = ledger.read_request(connection, rescue.donor_receipt_id)
    issued = store.issued_card(connection, rescue.donor_occurrence_id)
    return RescueContext(rescue, donor_piece, None if issued is None else issued['sheet_id'])


def register_rescue(connection, store, ledger, register, request, policy, read_sheet, read_retirement):
    existing = store.read(connection, request.request_id)
    if existing is not None:
        same = (existing.retirement_id, existing.donor_receipt_id) == (
            request.retirement_id, request.donor_receipt_id
        )
        if not same:
            raise DeskError('rescue_request_conflict')
        return existing

    retirement = read_retirement(request.retirement_id)
    recipient_sheet_id = retirement.sheet_id
    if store.for_retirement(connection, request.retirement_id) is not None:
        raise DeskError('sheet_already_rescued')

    donor = ledger.read_request(connection, request.donor_receipt_id)
    if donor is None:
        raise DeskError('unknown_receipt', 404)
    if donor.kind != 'card':
        raise DeskError('donor_receipt_not_card')
    if donor.sheet_id == recipient_sheet_id:
        raise DeskError('donor_sheet_must_differ')

    recipient_registration, _ = read_sheet(recipient_sheet_id)
    donor_registration, _ = read_sheet(donor.sheet_id)
    if recipient_registration.release_id != donor_registration.release_id:
        raise DeskError('frozen_release_mismatch')

    recipient_received = ledger.pieces_for_sheet(connection, recipient_sheet_id)
    if not any(piece.kind == 'art' for piece in recipient_received):
        raise DeskError('recipient_art_not_received')

    # A card already bound to a formal claim can never enter another one; this
    # is checked before the one-registration limits below.
    if register.find_issued_card(connection, donor.occurrence_id) is not None:
        raise DeskError('donor_card_already_issued')
    if store.for_recipient(connection, recipient_sheet_id) is not None:
        raise DeskError('sheet_already_rescued')
    if store.for_card(connection, donor.occurrence_id) is not None:
        raise DeskError('donor_card_already_registered')

    record = RescueRecord(
        request.request_id, request.retirement_id, request.donor_receipt_id,
        recipient_sheet_id, donor.sheet_id, donor.occurrence_id,
        recipient_registration.release_id, policy,
    )
    return store.save_rescue(connection, record)


def decide_claim(connection, store, ledger, sheet_id, received):
    context = read_rescue_context(connection, store, ledger, sheet_id)
    if context is not None:
        # The recipient sheet can only issue once its own art has been received;
        # the donor card completes the set through the rescue registration.
        recipient_art = received.pieces.get('art')
        if recipient_art is None:
            return ClaimDecision(False, None, context)
        if context.issued_to is not None:
            # Under first_issue the donor sheet may have signed the card out first.
            if context.issued_to != sheet_id:
                return ClaimDecision(False, RECIPIENT_LOST_FIRST_ISSUE_REASON, context)
        # No other holder has signed yet: under either policy this claim may take
        # the card (registration reserves it for the recipient; first_issue lets
        # the first claim win).
        return ClaimDecision(True, None, context)

    # A donor sheet keeps its ordinary readiness unless the policy reserves its
    # physical card for the recipient, or that card has already been signed out.
    rescue = store.for_donor_sheet(connection, sheet_id)
    if rescue is not None:
        donor_piece = ledger.read_request(connection, rescue.donor_receipt_id)
        issued = store.issued_card(connection, rescue.donor_occurrence_id)
        context = RescueContext(rescue, donor_piece, None if issued is None else issued['sheet_id'])
        if issued is not None:
            return ClaimDecision(False, DONOR_CARD_ISSUED_REASON, context)
        if rescue.policy == 'registration':
            return ClaimDecision(False, DONOR_RESERVED_REASON, context)
    return ClaimDecision(received.state == 'ready', None, None)


def build_rescue_package(registration, release, received, context):
    art = received.pieces.get('art')
    if art is None:
        raise DeskError('package_not_ready')
    if (art.sheet_id, art.job_id, art.kind) != (registration.sheet_id, registration.job_id, 'art'):
        raise DeskError('package_origin_mismatch')
    donor = context.donor_piece
    if donor.kind != 'card':
        raise DeskError('package_origin_mismatch')
    pieces = {
        'art': PackagePiece(release.pieces['art'].text, art),
        'card': PackagePiece(release.pieces['card'].text, donor),
    }
    rescue = {
        'request_id': context.rescue.request_id,
        'retirement_id': context.rescue.retirement_id,
    }
    return PackageSnapshot(
        registration.sheet_id, registration.job_id, release.release_id, pieces, rescue
    )
