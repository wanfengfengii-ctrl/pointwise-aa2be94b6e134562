"""Prepare a same-edition pair using only the original desk operations."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import at_desk, claim_card, prepare_sheet, request_json, take_piece
from fulfilment.service import build_service, running_service


def prepare(url):
    sample = json.loads(Path(__file__).with_name("sample.json").read_text(encoding="utf-8"))
    first = sample["sheets"][0]
    prepare_sheet(url, sample, first)
    at_desk(url, "/jobs", {"job_id": "J2", "release_id": first["release_id"], "sheets": ["S2"]})
    at_desk(url, "/fixture/clamps", {
        "job_id": "J2", "sheet_id": "S2", "slot": "L1", "cut": sample["cut"],
    })
    at_desk(url, "/cuts", {"job_id": "J2", "sheet_id": "S2", "action_id": "C2"})
    return {
        "art": take_piece(url, "C1", "art")["receipt"],
        "card": take_piece(url, "C2", "card")["receipt"],
    }


def check_v1(url):
    pieces = prepare(url)
    card_id = pieces["card"]["occurrence_id"]
    bad_status, rejection = request_json(url, "POST", "/receipts", {
        "receipt_id": "I-wrong", "occurrence_id": card_id, "sheet_id": "S1", "kind": "card",
    })
    recipient = at_desk(url, "/claims", {"claim_id": "Q1", "sheet_id": "S1"})
    take_piece(url, "C2", "art")
    donor = at_desk(url, "/claims", {"claim_id": "Q2", "sheet_id": "S2"})
    actual = {
        "recipient_art": pieces["art"]["sheet_id"],
        "recipient_card": at_desk(url, "/cuts/C1")["pieces"]["card"]["state"],
        "wrong_origin": [bad_status, rejection.get("error")],
        "recipient_claim": [recipient["state"], recipient["receipt"]],
        "donor_claim": [donor["state"], claim_card(donor)[1:]],
    }
    expected = {
        "recipient_art": "S1",
        "recipient_card": "pending",
        "wrong_origin": [422, "wrong_sheet_origin"],
        "recipient_claim": ["waiting", None],
        "donor_claim": ["issued", ["S2", card_id]],
    }
    if actual != expected:
        raise RuntimeError(f"Unexpected ordinary counter result: {actual}")
    return actual


def main():
    with TemporaryDirectory(prefix="card-rescue-v1-") as directory:
        with running_service(build_service(directory)) as url:
            result = check_v1(url)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
