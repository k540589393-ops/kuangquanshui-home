"""A workspace cannot grant extra device permissions through its output."""
import unittest
from studio.facilities import drip_program


class DripSource(unittest.TestCase):
    @staticmethod
    def program(stdout, ran=True, source="a"*16, ok=True):
        return drip_program({"source_sha256": "a"*16, "outcome": {
            "ran_written_version": ran, "run": {
                "ok": ok, "script_sha256": source, "stdout": stdout}}})

    def test_closed_schema(self):
        for value in ('{"drip":[1,11]}', '{"drip":[-1,13]}', '{"drip":[1,36]}',
                      '{"drip":[false,18]}', '{"drip":[1,18],"exec":"more"}',
                      '{"drip":[1,18]}\n{"drip":[1,18]}', 'x'*100, None):
            self.assertIsNone(self.program(value))
        self.assertEqual(self.program('{"drip": [0, 24]}\n'), [0,24])

    def test_unverified_program(self):
        for extra in (dict(ran=False),dict(source="b"*16),dict(ok=False)):
            self.assertIsNone(self.program('{"drip":[2,12]}',**extra))
