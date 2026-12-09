import unittest
from audit_renderer import audit_table


def fixture():
    return {
        "schema_version": "1.0",
        "message_ids": ["a", "b"],
        "variants": [0, 1],
        "rows": [
            {"message_id": m, "variant": v, "text": f"{m}:{v}"}
            for m in ("a", "b") for v in (0, 1)
        ],
    }


class RendererAuditTests(unittest.TestCase):
    def test_complete_injective_table(self):
        r = audit_table(fixture())
        self.assertTrue(r["lossless_public_inverse_given_variant"])
        self.assertFalse(r["semantic_readback_checked"])
        self.assertFalse(r["original_e10_q3_attack_suite_rerun"])

    def test_collision_is_reported(self):
        t = fixture()
        t["rows"][2]["text"] = t["rows"][0]["text"]
        r = audit_table(t)
        self.assertFalse(r["lossless_public_inverse_given_variant"])
        self.assertEqual(r["collision_groups"][0]["message_ids"], ["a", "b"])

    def test_missing_and_duplicate_pairs_rejected(self):
        t = fixture()
        t["rows"].pop()
        with self.assertRaises(ValueError):
            audit_table(t)
        t = fixture()
        t["rows"].append(t["rows"][0])
        with self.assertRaises(ValueError):
            audit_table(t)


if __name__ == "__main__":
    unittest.main()
