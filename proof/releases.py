import json
from dataclasses import asdict, dataclass

from desk_common import DeskError, PIECES
from proof.checks import validate_proof
from proof.geometry import CutLine, MillimetreRect, PaperBounds
from proof.layout import calculate_layout


@dataclass(frozen=True)
class FrozenPiece:
    text: str
    rect: MillimetreRect
    area_mm2: int


@dataclass(frozen=True)
class Release:
    release_id: str
    paper: PaperBounds
    cut: CutLine
    pieces: dict[str, FrozenPiece]

    @classmethod
    def from_payload(cls, data):
        pieces = {
            kind: FrozenPiece(piece['text'], MillimetreRect(**piece['rect']), piece['area_mm2'])
            for kind, piece in data['pieces'].items()
        }
        return cls(data['release_id'], PaperBounds(**data['paper']), CutLine(**data['cut']), pieces)


class ReleaseStore:
    def initialize(self, connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS releases (
                release_id TEXT PRIMARY KEY,
                snapshot TEXT NOT NULL
            )
        ''')

    def freeze(self, connection, release_id, draft):
        if self.find(connection, release_id) is not None:
            raise DeskError('release_exists')
        layout = calculate_layout(draft)
        errors = validate_proof(draft, layout)
        if errors:
            raise DeskError('proof_rejected', 422, details=[asdict(error) for error in errors])
        pieces = {}
        for kind in PIECES:
            measurement = layout.measurements[kind]
            pieces[kind] = FrozenPiece(draft.piece(kind).text, measurement.rect, measurement.area_mm2)
        release = Release(release_id, layout.paper, layout.cut, pieces)
        connection.execute(
            'INSERT INTO releases (release_id, snapshot) VALUES (?, ?)',
            (release_id, json.dumps(asdict(release), ensure_ascii=False)),
        )
        return release

    def find(self, connection, release_id):
        row = connection.execute(
            'SELECT snapshot FROM releases WHERE release_id = ?', (release_id,)
        ).fetchone()
        return Release.from_payload(json.loads(row['snapshot'])) if row else None
