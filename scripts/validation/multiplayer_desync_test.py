import unittest

from multiplayer_desync import DOMAINS, compare


class DesyncTest(unittest.TestCase):
    sample = " ".join(f"{name}={index:016x}" for index, name in enumerate(DOMAINS))
    host = f"multiplayer checkpoint role=host frame=2975 hash={'a'*16} {sample}"
    client = (
        f"multiplayer DESYNC: frame=2975 local={'b'*16} host={'a'*16} "
        f"local_frame=2979 last_matching_frame=2950 {sample.replace('feedback=0', 'feedback=f')}"
    )

    def test_delayed_match_uses_reported_hash(self):
        wrong = self.host.replace("hash=a", "hash=c")
        result = compare([wrong, self.host], [self.client, self.client.replace("2975", "3000")])
        self.assertEqual(result["last_matching_frame"], 2950)
        self.assertEqual(result["frame"], 2975)
        self.assertEqual(list(result["differences"]), ["feedback"])

    def test_missing_or_discarded_evidence(self):
        with self.assertRaisesRegex(ValueError, "no client desync"):
            compare([self.host], [self.host.replace("role=host", "role=client")])
        with self.assertRaisesRegex(ValueError, "no host checkpoint"):
            compare([self.host.replace("2975", "2979")], [self.client])
        with self.assertRaisesRegex(ValueError, "missing checkpoint"):
            compare([self.host], [self.client.split("feedback=")[0]])


if __name__ == "__main__":
    unittest.main()
