from pydantic import ValidationError

from app.schemas.deal import DealCreateRequest


def check_valid_request():
    data = DealCreateRequest(
        deal_name="Vietnam Tech Expo 2027",
        firstname="Nguyen",
        lastname="Van An",
        email="an.nguyen@example.com",
        phone="+84 90 123 4567",
        source="Facebook",
        event="Vietnam Tech Expo 2027",
        note="Interested in event sponsorship.",
    )

    assert data.phone == "+84901234567"
    assert data.email == "an.nguyen@example.com"

    print("[PASS] Valid request")


def check_phone_only():
    data = DealCreateRequest(
        deal_name="Phone-only customer",
        firstname="Test",
        lastname="Customer",
        phone="0901234567",
    )

    assert data.phone == "0901234567"

    print("[PASS] Phone-only request")


def check_missing_contact():
    try:
        DealCreateRequest(
            deal_name="Invalid customer",
            firstname="Test",
            lastname="Customer",
        )
    except ValidationError:
        print("[PASS] Missing email and phone rejected")
        return

    raise AssertionError("Invalid request was accepted")


def check_invalid_email():
    try:
        DealCreateRequest(
            deal_name="Invalid email",
            firstname="Test",
            lastname="Customer",
            email="not-an-email",
        )
    except ValidationError:
        print("[PASS] Invalid email rejected")
        return

    raise AssertionError("Invalid email was accepted")


if __name__ == "__main__":
    check_valid_request()
    check_phone_only()
    check_missing_contact()
    check_invalid_email()

    print("\nDeal request validation: SUCCESS")