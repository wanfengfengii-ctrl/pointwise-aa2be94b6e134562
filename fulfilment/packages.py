from dataclasses import dataclass, field

from desk_common import DeskError, PIECES
from receiving.ledger import ReceivedPiece


@dataclass(frozen=True)
class PackagePiece:
    text: str
    source: ReceivedPiece


@dataclass(frozen=True)
class PackageSnapshot:
    sheet_id: str
    job_id: str
    release_id: str
    pieces: dict[str, PackagePiece]
    rescue: dict | None = field(default=None)


def build_package(registration, release, eligibility):
    received = eligibility.received
    if not eligibility.ready or received.sheet_id != registration.sheet_id:
        raise DeskError('package_not_ready')
    if release.release_id != registration.release_id:
        raise DeskError('package_release_mismatch')

    pieces = {}
    for kind in PIECES:
        source = received.pieces[kind]
        if (source.sheet_id, source.job_id, source.kind) != (registration.sheet_id, registration.job_id, kind):
            raise DeskError('package_origin_mismatch')
        pieces[kind] = PackagePiece(release.pieces[kind].text, source)
    return PackageSnapshot(registration.sheet_id, registration.job_id, release.release_id, pieces)
