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


def check_v2(url, policy):
    """Retire S1's card outlet, register a rescue with S2's card, then claim."""
    pieces = prepare(url)
    donor_receipt_id = pieces["card"]["receipt_id"]
    retirement = at_desk(url, "/fixture/retire-card", {"request_id": "T1", "action_id": "C1"})
    cut_card = at_desk(url, "/cuts/C1")["pieces"]["card"]
    retired_push = request_json(url, "POST", "/fixture/advance", {
        "action_id": "C1", "kind": "card",
    })[0]
    take_piece(url, "C2", "art")
    rescue = at_desk(url, "/card-rescues", {
        "request_id": "X1", "retirement_id": "T1", "donor_receipt_id": donor_receipt_id,
    })
    donor = at_desk(url, "/claims", {"claim_id": "Q2", "sheet_id": "S2"})
    recipient = at_desk(url, "/claims", {"claim_id": "Q1", "sheet_id": "S1"})
    rescue_view = at_desk(url, "/card-rescues/X1")
    actual = {
        "policy": policy,
        "retired_card": cut_card,
        "retired_push_status": retired_push,
        "rescue": [rescue["recipient_sheet_id"], rescue["donor_sheet_id"], rescue["policy"]],
        "donor_claim": [donor["state"], donor["reason"]],
        "recipient_claim": [recipient["state"], recipient["reason"]],
        "issued_to": rescue_view["issued_to"],
    }
    if policy == "registration":
        expected_donor = ["waiting", "rescue_card_reserved_by_registration"]
        expected_recipient = ["issued", None]
        issued_to = "S1"
    else:
        expected_donor = ["issued", None]
        expected_recipient = ["waiting", "rescue_card_lost_first_issue"]
        issued_to = "S2"
    expected = {
        "policy": policy,
        "retired_card": {"state": "retired", "evidence": None},
        "retired_push_status": 409,
        "rescue": ["S1", "S2", policy],
        "donor_claim": expected_donor,
        "recipient_claim": expected_recipient,
        "issued_to": issued_to,
    }
    if actual != expected:
        raise RuntimeError(f"Unexpected rescue result under {policy}: {actual}")
    if recipient["state"] == "issued":
        package = recipient["receipt"]["package"]
        source = package["pieces"]["card"]["source"]
        if package["sheet_id"] != "S1" or package["rescue"] != {
            "request_id": "X1", "retirement_id": "T1",
        } or (source["sheet_id"], source["receipt_id"]) != ("S2", donor_receipt_id):
            raise RuntimeError(f"Unexpected rescue package: {package}")
    if retirement != at_desk(url, "/fixture/retire-card/T1"):
        raise RuntimeError("Retirement record did not replay identically")
    return actual


def main():
    results = []
    with TemporaryDirectory(prefix="card-rescue-v1-") as directory:
        with running_service(build_service(directory)) as url:
            results.append(("v1_ordinary", check_v1(url)))
    for policy in ("registration", "first_issue"):
        with TemporaryDirectory(prefix=f"card-rescue-v2-{policy}-") as directory:
            with running_service(build_service(directory, policy=policy)) as url:
                results.append((f"v2_{policy}", check_v2(url, policy)))
    print(json.dumps(dict(results), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
