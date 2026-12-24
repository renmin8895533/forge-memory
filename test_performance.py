"""Small equivalence fixtures. Native tests run in the production image without a DB."""

import unittest
from collections import Counter
from unittest.mock import patch

import numpy as np

import atelier
import reading
import speed
import textcore
from memory import tokens


class PerformanceTests(unittest.TestCase):
    def test_vector_wire(self):
        data = np.arange(2048, dtype=np.float32).reshape(2, 1024) / 1000
        vectors = speed.pack(data)
        self.assertEqual(vectors[0][:4], b"\x04\0\0\0")
        for row, raw in zip(data, vectors, strict=True):
            np.testing.assert_array_equal(speed.unpack(raw), row)
        with self.assertRaises(ValueError):
            speed.unpack(vectors[1][1:])
        data[0, -1] = np.nan
        with self.assertRaises(ValueError):
            speed.pack(data)

    def test_shortlist_filters_before_cutoff(self):
        rng = np.random.default_rng(27)
        matrix = rng.normal(size=(240, 1024)).astype("f4")
        matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
        q = speed.pack(matrix[:1])[0]
        ids = np.arange(240)
        entry = speed.Entry(7, matrix, ids, ids % 2 == 1, ids, np.ones(240), 0)
        with patch("speed._entry", return_value=entry):
            epoch, found = speed.shortlist(None, ("sample", True, 3, 234), q)
            eligible = ids[3:235:2]
            top = eligible[np.argsort(-(matrix[eligible] @ matrix[0]))[:60]]
            self.assertEqual(epoch, 7)
            self.assertTrue(set(top) <= set(found) <= set(eligible))
            self.assertEqual(speed.shortlist(None, ("sample", False, 11, 14), q), (7, [12, 14]))

    @unittest.skipUnless(textcore.ENABLED, "build native/textcore.rs into forge-text")
    def test_rust_text(self):
        lines = [
            "零。🚢",
            "山中有水，山中有月。",
            "？！",
            "7ZＡ，İ字 一",
            "“雨停了？”……",
            "「夜船」",
            '他说"你好"。',
            "…",
            "风" * 480,
        ]
        records = textcore.index(lines)
        for (size, words), line in zip(records, lines, strict=True):
            parsed = {
                k: int(v) for k, sep, v in [row.split("\t") for row in words.decode().splitlines()]
            }
            expected = Counter(tokens(line))
            self.assertEqual((size, parsed), (sum(expected.values()), dict(expected)))
        native = textcore.style(lines)
        source = "春水绕长堤树梢的月亮落在一盏新点的渔火里"
        sample = (source + "晨露初凝") * 9
        native_overlap = textcore.overlap(sample, source, 16)
        with patch.object(textcore, "ENABLED", False):
            self.assertEqual(native, reading.cadence(lines))
            self.assertEqual(native_overlap, atelier.overlap(sample, source))
        self.assertTrue(textcore.ENABLED)
