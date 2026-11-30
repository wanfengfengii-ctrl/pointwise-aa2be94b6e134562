from desk_common import DeskError
from fulfilment.receipts import ClaimResult


def read_claim(register, claim_id):
    with register.database.session() as connection:
        stored = register.find_claim(connection, claim_id)
    if stored is None:
        raise DeskError('unknown_claim', 404)
    request, receipt, reason = stored
    return ClaimResult.from_record(request, receipt, reason)
