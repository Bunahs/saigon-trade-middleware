import unittest

from app.integrations.hubspot.signature import (
    verify_signature_v3,
    normalize_hubspot_uri,
)


class TestHubSpotSignatureV3(unittest.TestCase):

    SECRET = "cfc68c0b-4b4e-4ef8-b764-95350e4ea479"

    PUBLIC_URL = (
        "https://webhook.site/"
        "335453f5-94b3-49d9-b684-a55354d4b8df"
    )

    TIMESTAMP = "1752613922216"

    BODY = (
        b'[{"eventId":531833541,'
        b'"subscriptionId":3923621,'
        b'"portalId":48807704,'
        b'"appId":16111050,'
        b'"occurredAt":1752613920733,'
        b'"subscriptionType":"contact.creation",'
        b'"attemptNumber":0,'
        b'"objectId":138017612137,'
        b'"changeFlag":"CREATED",'
        b'"changeSource":"CRM_UI",'
        b'"sourceId":"userId:76023669"}]'
    )

    SIGNATURE = (
        "gbj1XPRvUt0noT7i7fXfTzOD4sLzQmf0VT28ZYq0EYg="
    )

    def verify(self, **overrides):
        params = {
            "client_secret": self.SECRET,
            "public_url": self.PUBLIC_URL,
            "request_method": "POST",
            "query_string": b"",
            "request_body": self.BODY,
            "received_signature": self.SIGNATURE,
            "timestamp": self.TIMESTAMP,
            "now_ms": int(self.TIMESTAMP),
        }

        params.update(overrides)

        return verify_signature_v3(**params)

    def test_official_hubspot_reference_vector(self):
        self.assertTrue(self.verify())

    def test_invalid_signature_rejected(self):
        self.assertFalse(
            self.verify(received_signature="invalid-signature")
        )

    def test_modified_body_rejected(self):
        self.assertFalse(
            self.verify(
                request_body=self.BODY + b" "
            )
        )

    def test_expired_timestamp_rejected(self):
        self.assertFalse(
            self.verify(
                now_ms=int(self.TIMESTAMP) + 300001
            )
        )

    def test_future_timestamp_outside_tolerance_rejected(self):
        self.assertFalse(
            self.verify(
                now_ms=int(self.TIMESTAMP) - 300001
            )
        )

    def test_missing_signature_rejected(self):
        self.assertFalse(
            self.verify(received_signature="")
        )

    def test_query_normalization(self):
        uri = (
            "https://example.com/hubspot/webhook"
            "?redirect=https%3A%2F%2Fexample.com%2Fa%3Fb%3Dc"
            "&name=Jane%2CDoe"
        )

        normalized = normalize_hubspot_uri(uri)

        expected = (
            "https://example.com/hubspot/webhook"
            "?redirect=https://example.com/a?b%3Dc"
            "&name=Jane,Doe"
        )

        self.assertEqual(normalized, expected)

    def test_path_is_not_modified(self):
        uri = "https://example.com/a%2Fb?value=one"

        normalized = normalize_hubspot_uri(uri)

        self.assertEqual(
            normalized,
            "https://example.com/a%2Fb?value=one",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)